"""
Build Single Source Documentation System outputs.

Purpose:
  - Treat principles/standards/patterns as canonical sources
  - Build one normalized catalog model
  - Render synchronized outputs for HTML, SharePoint package, and document formats
  - Generate reusable policy/procedure/general-standard templates
  - Produce branded exports via pandoc with custom templates (DOCX, PDF, HTML)
  - Integrate template engine for variable substitution and fragment includes

Usage (PowerShell):
  python scripts\\build_single_source_doc_system.py
  python scripts\\build_single_source_doc_system.py --with-pandoc

Notes:
  - Pandoc with custom reference.docx / export.css / export_template.html is preferred.
  - Built-in Python fallbacks (python-docx, reportlab) are retained when pandoc is unavailable.
  - SharePoint output is generated as a branded upload-ready package + manifest.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence

try:
    from docx import Document  # type: ignore
except Exception:  # pragma: no cover
    Document = None  # type: ignore

try:
    from reportlab.lib.pagesizes import LETTER  # type: ignore
    from reportlab.pdfgen import canvas  # type: ignore
except Exception:  # pragma: no cover
    LETTER = None  # type: ignore
    canvas = None  # type: ignore

from template_engine import TemplateEngine, _parse_frontmatter


ROOT = Path(__file__).resolve().parent.parent

# Importable without installing the package, so a bare checkout can still build.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from docs_studio_publish.diagrams import (  # noqa: E402
    ROUTE_FORMATS,
    DiagramRenderReport,
    DiagramRenderUnavailable,
    find_diagrams,
    render_diagrams,
    rewrite_markdown,
)
from docs_studio_publish.errors import ExportToolchainError  # noqa: E402
from docs_studio_publish.lifecycle import GovernancePolicy, apply_status  # noqa: E402
from docs_studio_publish.model import MODEL_SCHEMA_VERSION, validate_model_schema  # noqa: E402
from docs_studio_publish.process import run_hidden  # noqa: E402
from docs_studio_publish.quality import (  # noqa: E402
    evaluate_model_quality,
    render_adoption_report,
)
from docs_studio_publish.toolchain import (  # noqa: E402
    evaluate_export_toolchain,
    find_executable,
    load_export_toolchain,
    render_toolchain_report,
    resolve_launch_argv,
)

CONFIG_PATH = ROOT / "docs" / "single_source" / "doc_system_config.v1.json"

EXPORT_TEMPLATES_DIR = ROOT / "docs" / "single_source" / "export_templates"
FRAGMENTS_DIR = ROOT / "docs" / "single_source" / "fragments"
REFERENCE_DOCX = EXPORT_TEMPLATES_DIR / "reference.docx"
EXPORT_CSS = EXPORT_TEMPLATES_DIR / "export.css"
EXPORT_HTML_TEMPLATE = EXPORT_TEMPLATES_DIR / "export_template.html"


@dataclass
class BuildContext:
    config: Dict[str, Any]
    out_root: Path
    model_path: Path
    html_path: Path
    docs_dir: Path
    sharepoint_dir: Path
    template_engine: TemplateEngine = field(default_factory=lambda: TemplateEngine())


def read_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader((ln for ln in f if ln.strip()))]


def parse_principles_md(path: Path) -> List[Dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    out: List[Dict[str, str]] = []
    current_domain = ""
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()

        domain_match = re.match(r"^##\s+Principle Domain\s+\d+\s+—\s+(.+?)\s*$", line)
        if domain_match:
            current_domain = domain_match.group(1).strip()
            i += 1
            continue

        principle_match = re.match(r"^\s*-\s+\*\*([A-Z]{2,5}-\d{2})\s+—\s+(.+?)\*\*\s*$", line)
        if principle_match:
            pid = principle_match.group(1).strip()
            title = principle_match.group(2).strip()
            statement = ""
            j = i + 1
            while j < len(lines):
                nxt = lines[j].rstrip()
                if nxt.startswith("## ") or nxt.startswith("- **") or nxt.startswith("---"):
                    break
                if re.match(r"^\s{2,}\S+", nxt):
                    statement = nxt.strip()
                    break
                j += 1
            out.append({"id": pid, "domain": current_domain, "title": title, "statement": statement})
        i += 1
    return out


def parse_individual_principles(glob_pattern: str) -> List[Dict[str, str]]:
    """Discover individual principle markdown files and parse their YAML frontmatter."""
    principles: List[Dict[str, str]] = []
    for path in sorted(ROOT.glob(glob_pattern)):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        pid = meta.get("principle_id", "")
        if not pid:
            m = re.match(r"^([A-Z]{2,5}-\d{2})", path.stem)
            if m:
                pid = m.group(1)
            else:
                continue
        statement = _extract_section(body, "Principle Statement")
        principles.append({
            "id": pid,
            "domain": meta.get("domain", ""),
            "title": meta.get("title", ""),
            "statement": statement,
            "source_path": str(path.relative_to(ROOT)).replace("\\", "/"),
        })
    return principles


def parse_patterns(patterns_glob: str) -> List[Dict[str, Any]]:
    # Example: docs/standards/patterns/PAT-*.md
    pattern_path = ROOT / patterns_glob
    parent = pattern_path.parent
    name_glob = pattern_path.name

    patterns: List[Dict[str, Any]] = []
    for path in sorted(parent.glob(name_glob)):
        t = path.read_text(encoding="utf-8")

        def m1(rx: str) -> str:
            m = re.search(rx, t, flags=re.M)
            return m.group(1).strip() if m else ""

        pid = m1(r"^\s*-\s+\*\*Pattern ID\*\*:\s+`([^`]+)`\s*$") or path.stem.split("_")[0]
        name = m1(r"^\s*-\s+\*\*Name\*\*:\s+(.+?)\s*$") or path.stem
        primary_domain = m1(r"^\s*-\s+\*\*Primary domain\*\*:\s+(.+?)\s*$")
        togaf_domain = m1(r"^\s*-\s+\*\*TOGAF domain\*\*:\s+(.+?)\s*$")
        status = m1(r"^\s*-\s+\*\*Status\*\*:\s+(.+?)\s*$")
        version = m1(r"^\s*-\s+\*\*Version\*\*:\s+(.+?)\s*$")
        last_reviewed = m1(r"^\s*-\s+\*\*Last reviewed\*\*:\s+(.+?)\s*$")

        summary = ""
        paras = [x.strip() for x in re.split(r"\n\s*\n+", t) if x.strip()]
        if len(paras) > 1:
            summary = re.sub(r"\s+", " ", paras[1]).strip()

        satisfies: List[str] = []
        block_match = re.search(
            r"\*\*Satisfies standards \(IDs\)\*\*(.*?)(\n\*\*Derived from principles|\n---|\n## )",
            t,
            flags=re.S,
        )
        block = block_match.group(1) if block_match else ""
        for line in block.splitlines():
            for sid in re.findall(r"`([A-Z]{2,6}-\d{2})`", line):
                if sid not in satisfies:
                    satisfies.append(sid)

        principles: List[str] = []
        p_block_match = re.search(
            r"\*\*Derived from principles \(IDs\)\*\*(.*?)(\n\*\*Governance references|\n---|\n## )",
            t,
            flags=re.S,
        )
        p_block = p_block_match.group(1) if p_block_match else ""
        for line in p_block.splitlines():
            for pid_match in re.findall(r"`([A-Z]{2,5}-\d{2})`", line):
                if pid_match not in principles:
                    principles.append(pid_match)

        patterns.append(
            {
                "id": pid,
                "name": name,
                "primary_domain": primary_domain,
                "togaf_domain": togaf_domain,
                "status": status,
                "version": version,
                "last_reviewed": last_reviewed,
                "summary": summary,
                "satisfies_standard_ids": satisfies,
                "derived_principle_ids": principles,
                "source_path": str(path.relative_to(ROOT)).replace("\\", "/"),
            }
        )

    return patterns


def parse_individual_standards(glob_pattern: str) -> List[Dict[str, Any]]:
    """Discover individual standard markdown files and parse their YAML frontmatter.

    Returns a list of standard dicts compatible with the model format.
    """
    standards: List[Dict[str, Any]] = []
    for path in sorted(ROOT.glob(glob_pattern)):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        sid = meta.get("standard_id", "")
        if not sid:
            continue

        def _to_list(val: Any) -> List[str]:
            if isinstance(val, list):
                return [str(v).strip() for v in val if str(v).strip()]
            if isinstance(val, str) and val:
                return [v.strip() for v in val.replace(",", ";").split(";") if v.strip()]
            return []

        statement = _extract_section(body, "Standard Statement")
        statement_items = _extract_section_items(body, "Standard Statement")

        standards.append({
            "id": sid,
            "title": meta.get("title", ""),
            "domain": meta.get("domain", ""),
            "togaf_domain": meta.get("togaf_domain", ""),
            "phase": meta.get("phase", ""),
            "fast_path_gate": bool(meta.get("fast_path_gate", False)),
            "severity": meta.get("severity", ""),
            "status": meta.get("status", ""),
            "version": meta.get("version", ""),
            "owner_group": meta.get("owner", ""),
            "statement": statement,
            "statement_short": short(statement, 220),
            "statement_items": statement_items,
            "derived_principle_ids": _to_list(meta.get("derived_principles")),
            "reference_ids": _to_list(meta.get("reference_ids")),
            "required_fields": _to_list(meta.get("required_fields")),
            "evidence_types": _to_list(meta.get("evidence_types")),
            "verification_summary": meta.get("verification_summary", ""),
            "source_path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "has_individual_file": True,
        })

    return standards


_SECTION_NUMBER_PREFIX = r"(?:\d+(?:\.\d+)*\.?[ \t]+)?"
_BULLET_PREFIX_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _section_body(body: str, heading: str) -> str:
    """Return the raw markdown body of a `##` section, located by heading name.

    Authored content is inconsistent about section numbering (`## 1. X` versus
    `## X`) and about pluralization (`Standard Statement` versus `Standard
    Statements`). Both are tolerated: requiring the exact singular numbered form
    silently resolved the statement of every standard to an empty string.
    """
    pattern = re.compile(
        rf"^##[ \t]+{_SECTION_NUMBER_PREFIX}{re.escape(heading)}s?[ \t]*\r?$"
        r"\n(.*?)(?=^##[ \t]|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(body)
    return match.group(1) if match else ""


def _extract_section(body: str, heading: str) -> str:
    """Extract a section as single-line prose, with list markers removed."""
    section = _section_body(body, heading)
    if not section:
        return ""
    lines = [_BULLET_PREFIX_RE.sub("", raw).strip() for raw in section.splitlines()]
    return _collapse_ws(" ".join(line for line in lines if line))


def _extract_section_items(body: str, heading: str) -> List[str]:
    """Extract a section's authored list items, preserving them individually.

    Downstream control catalogs (AuditBoard, Collibra) map one requirement to
    one row, so the individual statements matter more than the joined prose.
    """
    items = [
        _collapse_ws(_BULLET_PREFIX_RE.sub("", raw))
        for raw in _section_body(body, heading).splitlines()
        if _BULLET_PREFIX_RE.match(raw)
    ]
    return [item for item in items if item]


def regenerate_csv_index(standards: List[Dict[str, Any]], csv_path: Path) -> None:
    """Regenerate the enterprise CSV catalog from individual standard metadata."""
    fieldnames = [
        "standard_id", "title", "domain", "togaf_domain", "phase",
        "fast_path_gate", "default_severity", "status", "version",
        "owner_group", "statement", "derived_principle_ids",
        "where_derived_reference_ids", "required_fields",
        "evidence_types", "verification_summary",
    ]
    rows = sorted(standards, key=lambda s: s.get("id", ""))
    ensure_dir(csv_path.parent)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for s in rows:
            writer.writerow({
                "standard_id": s.get("id", ""),
                "title": s.get("title", ""),
                "domain": s.get("domain", ""),
                "togaf_domain": s.get("togaf_domain", ""),
                "phase": s.get("phase", ""),
                "fast_path_gate": str(s.get("fast_path_gate", False)).lower(),
                "default_severity": s.get("severity", ""),
                "status": s.get("status", ""),
                "version": s.get("version", ""),
                "owner_group": s.get("owner_group", ""),
                "statement": s.get("statement", ""),
                "derived_principle_ids": ";".join(s.get("derived_principle_ids", [])),
                "where_derived_reference_ids": ";".join(s.get("reference_ids", [])),
                "required_fields": ";".join(s.get("required_fields", [])),
                "evidence_types": ";".join(s.get("evidence_types", [])),
                "verification_summary": s.get("verification_summary", ""),
            })
    print(f"[build] Regenerated CSV index: {csv_path.relative_to(ROOT)} ({len(rows)} standards)")


def _standards_from_csv(csv_path: Path) -> List[Dict[str, Any]]:
    """Parse standards from the enterprise CSV catalog (legacy path)."""
    standards_raw = read_csv_rows(csv_path)
    standards: List[Dict[str, Any]] = []
    for r in standards_raw:
        standards.append({
            "id": r.get("standard_id", ""),
            "title": r.get("title", ""),
            "domain": r.get("domain", ""),
            "togaf_domain": r.get("togaf_domain", ""),
            "phase": r.get("phase", ""),
            "fast_path_gate": (r.get("fast_path_gate", "") or "").lower() == "true",
            "severity": r.get("default_severity", ""),
            "status": r.get("status", ""),
            "version": r.get("version", ""),
            "owner_group": r.get("owner_group", ""),
            "statement": r.get("statement", ""),
            "statement_short": short(r.get("statement", ""), 220),
            "derived_principle_ids": [x.strip() for x in (r.get("derived_principle_ids", "") or "").split(";") if x.strip()],
            "reference_ids": [x.strip() for x in (r.get("where_derived_reference_ids", "") or "").split(";") if x.strip()],
            "required_fields": [x.strip() for x in (r.get("required_fields", "") or "").split(";") if x.strip()],
            "evidence_types": [x.strip() for x in (r.get("evidence_types", "") or "").split(";") if x.strip()],
            "verification_summary": r.get("verification_summary", ""),
            "source_path": str(csv_path.relative_to(ROOT)).replace("\\", "/"),
        })
    print(f"[build] Loaded {len(standards)} standards from CSV: {csv_path.name}")
    return standards


def _resolve_source_with_fallback(primary_rel: str, fallback_rel: str) -> Path:
    primary = ROOT / primary_rel
    if primary.exists():
        return primary
    fallback = ROOT / fallback_rel
    return fallback


def short(s: str, n: int = 220) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def get_source_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            return (proc.stdout or "").strip()
    except Exception:
        pass
    return ""


def compute_bundle_hash(paths: Iterable[Path]) -> str:
    """Compute a deterministic bundle hash from file names + bytes."""
    digest = hashlib.sha256()
    unique: Dict[str, Path] = {}
    for p in paths:
        if not p.exists() or not p.is_file():
            continue
        unique[p.name] = p
    for name in sorted(unique.keys()):
        p = unique[name]
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(hashlib.sha256(p.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\x00")
    return digest.hexdigest()


def build_model(cfg: Dict[str, Any]) -> Dict[str, Any]:
    src = cfg["source_of_truth"]
    standards_csv_path = _resolve_source_with_fallback(
        src["standards_catalog_csv"],
        "docs/EAFoundations/Standards/standards_catalog.enterprise.v1.csv",
    )
    patterns_glob = src["patterns_glob"]
    if not (ROOT / patterns_glob).parent.exists():
        patterns_glob = "DocsStudio/EAFoundations/Patterns/PAT-*.md"

    principles_individual_glob = src.get("principles_individual_glob", "")
    if principles_individual_glob and list(ROOT.glob(principles_individual_glob)):
        principles = parse_individual_principles(principles_individual_glob)
        print(f"[build] Loaded {len(principles)} principles from individual files")
    else:
        principles_path = _resolve_source_with_fallback(
            src.get("principles_markdown", ""),
            "docs/EAFoundations/Principles/standards_principles.md",
        )
        principles = parse_principles_md(principles_path)
        print(f"[build] Loaded {len(principles)} principles from consolidated markdown")

    patterns = parse_patterns(patterns_glob)

    individual_glob = src.get("standards_individual_glob", "")
    if individual_glob:
        found = list(ROOT.glob(individual_glob))
        if found:
            standards = parse_individual_standards(individual_glob)
            print(f"[build] Loaded {len(standards)} standards from individual files")
        else:
            standards = _standards_from_csv(standards_csv_path)
    else:
        standards = _standards_from_csv(standards_csv_path)

    principle_by_id = {p["id"]: p for p in principles}
    standard_by_id = {s["id"]: s for s in standards}

    # Traceability indexes
    principle_to_standards: Dict[str, List[str]] = {p["id"]: [] for p in principles}
    principle_to_patterns: Dict[str, List[str]] = {p["id"]: [] for p in principles}
    standard_to_patterns: Dict[str, List[str]] = {s["id"]: [] for s in standards}

    for s in standards:
        for pid in s["derived_principle_ids"]:
            if pid in principle_to_standards:
                principle_to_standards[pid].append(s["id"])

    for pat in patterns:
        for sid in pat["satisfies_standard_ids"]:
            if sid in standard_to_patterns:
                standard_to_patterns[sid].append(pat["id"])
        for pid in pat["derived_principle_ids"]:
            if pid in principle_to_patterns:
                principle_to_patterns[pid].append(pat["id"])

    # Deduplicate and sort traceability lists
    for k in list(principle_to_standards.keys()):
        principle_to_standards[k] = sorted(set(principle_to_standards[k]))
    for k in list(principle_to_patterns.keys()):
        principle_to_patterns[k] = sorted(set(principle_to_patterns[k]))
    for k in list(standard_to_patterns.keys()):
        standard_to_patterns[k] = sorted(set(standard_to_patterns[k]))

    # Enrich documents with traceability
    for p in principles:
        p["supports_standard_ids"] = principle_to_standards.get(p["id"], [])
        p["supports_pattern_ids"] = principle_to_patterns.get(p["id"], [])

    for s in standards:
        s["supported_by_pattern_ids"] = standard_to_patterns.get(s["id"], [])
        s["derived_principles"] = [principle_by_id[pid] for pid in s["derived_principle_ids"] if pid in principle_by_id]

    for pat in patterns:
        pat["satisfies_standards"] = [standard_by_id[sid] for sid in pat["satisfies_standard_ids"] if sid in standard_by_id]
        pat["derived_principles"] = [principle_by_id[pid] for pid in pat["derived_principle_ids"] if pid in principle_by_id]

    return {
        "version": cfg.get("version", "v1"),
        "schema_version": MODEL_SCHEMA_VERSION,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "counts": {
            "principles": len(principles),
            "standards": len(standards),
            "patterns": len(patterns),
        },
        "principles": principles,
        "standards": standards,
        "patterns": patterns,
        "traceability": {
            "principle_to_standards": principle_to_standards,
            "principle_to_patterns": principle_to_patterns,
            "standard_to_patterns": standard_to_patterns,
        },
    }


def render_html_site(model: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    title = cfg.get("name", "Single Source Documentation System")
    counts = model.get("counts", {})

    def esc(s: str) -> str:
        return (
            (s or "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    principles_html = "".join(
        f"""
        <div class="card">
          <div class="chip chip-principle">{esc(p["id"])}</div>
          <h3>{esc(p["title"])}</h3>
          <p class="meta">{esc(p["domain"])}</p>
          <p>{esc(short(p.get("statement", ""), 180))}</p>
          <p class="trace">Standards: {len(p.get("supports_standard_ids", []))} | Patterns: {len(p.get("supports_pattern_ids", []))}</p>
        </div>
        """
        for p in model.get("principles", [])
    )

    standards_html = "".join(
        f"""
        <div class="card">
          <div class="chip chip-standard">{esc(s["id"])}</div>
          <h3>{esc(s["title"])}</h3>
          <p class="meta">{esc(s["domain"])} | {esc(s.get("phase", ""))} | {esc(s.get("severity", ""))}</p>
          <p>{esc(short(s.get("statement", ""), 200))}</p>
          <p class="trace">Derived Principles: {len(s.get("derived_principle_ids", []))} | Patterns: {len(s.get("supported_by_pattern_ids", []))}</p>
        </div>
        """
        for s in model.get("standards", [])
    )

    patterns_html = "".join(
        f"""
        <div class="card">
          <div class="chip chip-pattern">{esc(p["id"])}</div>
          <h3>{esc(p["name"])}</h3>
          <p class="meta">{esc(p.get("primary_domain", ""))}</p>
          <p>{esc(short(p.get("summary", ""), 200))}</p>
          <p class="trace">Satisfies Standards: {len(p.get("satisfies_standard_ids", []))}</p>
        </div>
        """
        for p in model.get("patterns", [])
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{esc(title)}</title>
  <style>
    :root {{
      --bg: #f6f7f9; --panel: #fff; --border: #dde3ec; --text: #0b1220; --muted: #5a677a; --brand: #1e3a8a;
      --p: #0369a1; --s: #7c3aed; --pt: #047857;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: Inter, Segoe UI, Arial, sans-serif; color: var(--text); background: var(--bg); }}
    header {{ background: var(--panel); border-bottom: 1px solid var(--border); padding: 18px 24px; position: sticky; top: 0; }}
    h1 {{ margin: 0 0 6px; font-size: 22px; }}
    .muted {{ color: var(--muted); margin: 0; font-size: 13px; }}
    main {{ padding: 20px 24px 40px; max-width: 1280px; margin: 0 auto; }}
    .summary {{ display: grid; grid-template-columns: repeat(3, minmax(160px, 1fr)); gap: 12px; margin-bottom: 18px; }}
    .kpi {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }}
    .kpi .n {{ font-size: 28px; font-weight: 700; line-height: 1; margin-bottom: 6px; }}
    .kpi .l {{ font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
    section {{ margin-top: 24px; }}
    section h2 {{ font-size: 18px; margin: 0 0 10px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }}
    .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }}
    .card h3 {{ font-size: 15px; margin: 6px 0 6px; }}
    .card p {{ margin: 0 0 8px; font-size: 13px; line-height: 1.45; }}
    .card .meta {{ color: var(--muted); font-size: 12px; }}
    .trace {{ color: var(--muted); font-size: 12px; border-top: 1px dashed var(--border); padding-top: 8px; margin-top: 8px; }}
    .chip {{ display: inline-block; border-radius: 999px; font-size: 11px; font-weight: 600; padding: 2px 8px; }}
    .chip-principle {{ background: #e0f2fe; color: var(--p); }}
    .chip-standard {{ background: #f3e8ff; color: var(--s); }}
    .chip-pattern {{ background: #dcfce7; color: var(--pt); }}
  </style>
</head>
<body>
  <header>
    <h1>{esc(title)}</h1>
    <p class="muted">Single source model generated at {esc(model.get("generated_at", ""))}. Update source files once; rebuild to propagate everywhere.</p>
  </header>
  <main>
    <div class="summary">
      <div class="kpi"><div class="n">{counts.get("principles", 0)}</div><div class="l">Principles</div></div>
      <div class="kpi"><div class="n">{counts.get("standards", 0)}</div><div class="l">Standards</div></div>
      <div class="kpi"><div class="n">{counts.get("patterns", 0)}</div><div class="l">Patterns</div></div>
    </div>

    <section>
      <h2>Principles</h2>
      <div class="grid">{principles_html}</div>
    </section>

    <section>
      <h2>Standards</h2>
      <div class="grid">{standards_html}</div>
    </section>

    <section>
      <h2>Patterns</h2>
      <div class="grid">{patterns_html}</div>
    </section>
  </main>
</body>
</html>
"""


def render_markdown_catalog(model: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    out: List[str] = []
    out.append(f"# {cfg.get('name', 'Single Source Documentation System')}")
    out.append("")
    out.append(f"Generated: {model.get('generated_at', '')}")
    out.append("")
    out.append("## Principles")
    out.append("")
    for p in model.get("principles", []):
        out.append(f"### {p['id']} — {p['title']}")
        out.append(f"- Domain: {p.get('domain', '')}")
        out.append(f"- Statement: {p.get('statement', '')}")
        out.append(f"- Supports standards: {', '.join(p.get('supports_standard_ids', [])) or 'None'}")
        out.append(f"- Supports patterns: {', '.join(p.get('supports_pattern_ids', [])) or 'None'}")
        out.append("")

    out.append("## Standards")
    out.append("")
    for s in model.get("standards", []):
        out.append(f"### {s['id']} — {s['title']}")
        out.append(f"- Domain: {s.get('domain', '')}")
        out.append(f"- Phase: {s.get('phase', '')}")
        out.append(f"- Severity: {s.get('severity', '')}")
        out.append(f"- Statement: {s.get('statement', '')}")
        out.append(f"- Derived principles: {', '.join(s.get('derived_principle_ids', [])) or 'None'}")
        out.append(f"- Supported by patterns: {', '.join(s.get('supported_by_pattern_ids', [])) or 'None'}")
        out.append("")

    out.append("## Patterns")
    out.append("")
    for p in model.get("patterns", []):
        out.append(f"### {p['id']} — {p['name']}")
        out.append(f"- Primary domain: {p.get('primary_domain', '')}")
        out.append(f"- Summary: {p.get('summary', '')}")
        out.append(f"- Satisfies standards: {', '.join(p.get('satisfies_standard_ids', [])) or 'None'}")
        out.append("")

    return "\n".join(out).strip() + "\n"


def build_styled_templates(cfg: Dict[str, Any]) -> Dict[str, str]:
    today = dt.date.today()

    def next_date(days: int) -> str:
        return (today + dt.timedelta(days=days)).isoformat()

    template_cfg = cfg.get("document_templates", {})
    policy_owner = template_cfg.get("policy", {}).get("default_owner", "Enterprise Architecture")
    policy_days = int(template_cfg.get("policy", {}).get("default_review_cycle_days", 365))
    procedure_owner = template_cfg.get("procedure", {}).get("default_owner", "Architecture Operations")
    procedure_days = int(template_cfg.get("procedure", {}).get("default_review_cycle_days", 180))
    std_owner = template_cfg.get("general_standard", {}).get("default_owner", "Architecture Governance")
    std_days = int(template_cfg.get("general_standard", {}).get("default_review_cycle_days", 365))

    policy = f"""# Policy Template (Styled)

## Cover
- Document Type: Policy
- Policy ID: POL-XXX
- Version: v1.0
- Status: Draft
- Owner: {policy_owner}
- Effective Date: {today.isoformat()}
- Next Review Date: {next_date(policy_days)}

## 1. Purpose
[Insert purpose]

## 2. Scope
[Insert scope]

## 3. Policy Statements
1. [Statement 1]
2. [Statement 2]
3. [Statement 3]

## 4. Roles and Responsibilities
- Policy Owner: [Responsibility]
- Approvers: [Responsibility]
- Implementers: [Responsibility]

## 5. Compliance and Exceptions
- Compliance Expectations: [Details]
- Exception Process: [Details]

## 6. Traceability
- Related Principles: [IDs]
- Related Standards: [IDs]
- Related Patterns: [IDs]
"""

    procedure = f"""# Procedure Template (Styled)

## Cover
- Document Type: Procedure
- Procedure ID: PROC-XXX
- Version: v1.0
- Status: Draft
- Owner: {procedure_owner}
- Effective Date: {today.isoformat()}
- Next Review Date: {next_date(procedure_days)}

## 1. Purpose
[Insert purpose]

## 2. Scope and Preconditions
- Scope: [Insert scope]
- Preconditions: [Insert preconditions]
- Inputs: [Insert inputs]

## 3. Procedure Steps
1. [Step 1]
2. [Step 2]
3. [Step 3]
4. [Step 4]
5. [Step 5]

## 4. Controls and Verification
- Control Points: [Details]
- Verification Evidence: [Details]
- Escalation Path: [Details]

## 5. Outputs and Records
- Outputs: [Details]
- Record Retention: [Details]
"""

    standard = f"""# General Standard Template (Styled)

## Cover
- Document Type: Standard
- Standard ID: STD-XXX
- Version: v1.0
- Status: Draft
- Owner: {std_owner}
- Effective Date: {today.isoformat()}
- Next Review Date: {next_date(std_days)}

## 1. Standard Statement
[Insert standard statement]

## 2. Rationale
[Insert rationale]

## 3. Applicability
[Insert applicability]

## 4. Requirements
1. [Requirement 1]
2. [Requirement 2]
3. [Requirement 3]

## 5. Verification and Evidence
- Verification Method: [Details]
- Required Evidence: [Details]
- Non-Compliance Handling: [Details]

## 6. Exceptions / Waivers
[Insert waiver policy]
"""

    return {
        "policy_template.styled.md": policy,
        "procedure_template.styled.md": procedure,
        "general_standard_template.styled.md": standard,
    }


def _has_pandoc() -> bool:
    return shutil.which("pandoc") is not None


def branded_pandoc_export(
    source_md: Path, out_file: Path, fmt: str, metadata: Dict[str, str] | None = None,
) -> str:
    """Run pandoc with branded templates for the given format.

    fmt: 'docx', 'html', or 'pdf'
    """
    pandoc = shutil.which("pandoc")
    if not pandoc:
        return "skip:no-pandoc"

    ensure_dir(out_file.parent)
    cmd: List[str] = [pandoc, str(source_md), "-o", str(out_file), "--standalone"]

    if fmt == "docx" and REFERENCE_DOCX.exists():
        cmd += [f"--reference-doc={REFERENCE_DOCX}"]
        cmd += ["--toc", "--toc-depth=3"]

    elif fmt == "html":
        if EXPORT_HTML_TEMPLATE.exists():
            cmd += [f"--template={EXPORT_HTML_TEMPLATE}"]
        if EXPORT_CSS.exists():
            cmd += [f"--css={EXPORT_CSS}"]
        cmd += ["--toc", "--toc-depth=3", "--self-contained"]
        cmd += ["--metadata", "toc=true"]

    elif fmt == "pdf":
        if EXPORT_CSS.exists():
            cmd += [f"--css={EXPORT_CSS}"]
        cmd += ["--toc", "--toc-depth=3"]
        cmd += ["--pdf-engine=weasyprint"]

    if metadata:
        for k, v in metadata.items():
            cmd += ["--metadata", f"{k}={v}"]

    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120)
        return f"ok:{fmt}:pandoc"
    except FileNotFoundError:
        return f"skip:{fmt}:pandoc-not-found"
    except subprocess.TimeoutExpired:
        return f"error:{fmt}:timeout"
    except subprocess.CalledProcessError as e:
        return f"error:{fmt}:pandoc:{(e.stderr or e.stdout or '').strip()[:300]}"


def _markdown_to_plain_lines(md_text: str) -> List[str]:
    lines: List[str] = []
    for raw in md_text.splitlines():
        line = raw.rstrip()
        if not line:
            lines.append("")
            continue
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"^\s*[-*]\s+", "• ", line)
        line = re.sub(r"^\s*\d+\.\s+", "• ", line)
        line = line.replace("**", "").replace("`", "")
        lines.append(line)
    return lines


def fallback_docx_convert(source_md: Path, out_docx: Path) -> str:
    if Document is None:
        return "skip:no-python-docx"
    try:
        text = source_md.read_text(encoding="utf-8")
        lines = _markdown_to_plain_lines(text)
        doc = Document()
        title_written = False
        for line in lines:
            if not line.strip():
                doc.add_paragraph("")
                continue
            if not title_written:
                doc.add_heading(line.strip(), level=0)
                title_written = True
                continue
            if line.startswith("• "):
                doc.add_paragraph(line[2:].strip(), style="List Bullet")
            else:
                doc.add_paragraph(line)
        ensure_dir(out_docx.parent)
        doc.save(str(out_docx))
        return "ok:docx:fallback"
    except Exception as e:  # pragma: no cover
        return f"error:docx:fallback:{e}"


def fallback_pdf_convert(source_md: Path, out_pdf: Path) -> str:
    if canvas is None or LETTER is None:
        return "skip:no-reportlab"
    try:
        text = source_md.read_text(encoding="utf-8")
        lines = _markdown_to_plain_lines(text)
        ensure_dir(out_pdf.parent)
        c = canvas.Canvas(str(out_pdf), pagesize=LETTER)
        width, height = LETTER
        x = 54
        y = height - 54
        c.setFont("Helvetica-Bold", 16)
        title = source_md.stem.replace("_", " ")
        c.drawString(x, y, title)
        y -= 24
        c.setFont("Helvetica", 10)
        for line in lines:
            if y < 54:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = height - 54
            draw_line = line if line else " "
            for chunk in [draw_line[i : i + 110] for i in range(0, len(draw_line), 110)] or [" "]:
                c.drawString(x, y, chunk)
                y -= 14
        c.save()
        return "ok:pdf:fallback"
    except Exception as e:  # pragma: no cover
        return f"error:pdf:fallback:{e}"


def _extract_metadata_for_pandoc(source_md: Path) -> Dict[str, str]:
    """Pull YAML frontmatter metadata into a dict for pandoc --metadata flags."""
    try:
        from template_engine import _parse_frontmatter
        text = source_md.read_text(encoding="utf-8")
        meta, _ = _parse_frontmatter(text)
        return {k: str(v) for k, v in meta.items() if v}
    except Exception:
        return {}


def convert_markdown_exports(
    source_md: Path,
    prefer_pandoc: bool = True,
    formats: tuple[str, ...] = ("docx", "html", "pdf"),
) -> Dict[str, str]:
    """Convert a markdown file to branded DOCX, HTML, and/or PDF."""
    results: Dict[str, str] = {}
    meta = _extract_metadata_for_pandoc(source_md) if prefer_pandoc else {}

    for fmt in formats:
        suffix_map = {"docx": ".docx", "html": ".export.html", "pdf": ".pdf"}
        out_path = source_md.with_suffix(suffix_map.get(fmt, f".{fmt}"))

        res = "skip:not-run"
        if prefer_pandoc:
            res = branded_pandoc_export(source_md, out_path, fmt, metadata=meta)

        if not res.startswith("ok:"):
            if fmt == "docx":
                out_path = source_md.with_suffix(".docx")
                res = fallback_docx_convert(source_md, out_path)
            elif fmt == "pdf":
                out_path = source_md.with_suffix(".pdf")
                res = fallback_pdf_convert(source_md, out_path)

        results[fmt] = res

    return results


def _build_readme_html(model: Dict[str, Any], package_files: List[Dict[str, str]]) -> str:
    """Generate a branded README.html landing page for the SharePoint package."""
    counts = model.get("counts", {})
    rows = "\n".join(
        f'<tr><td>{f["name"]}</td><td>{f["type"]}</td>'
        f'<td>{f.get("size", "—")}</td></tr>'
        for f in package_files
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>ArchPort Documentation Package</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
  :root {{ --brand:#1e3a8a; --text:#0b1220; --muted:#5a677a; --border:#dde3ec; --bg:#f6f7f9; --panel:#fff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:'Inter',system-ui,sans-serif; color:var(--text); background:var(--bg); }}
  .banner {{ background:linear-gradient(135deg,var(--brand),#3b82f6); color:#fff; padding:3rem 2rem; text-align:center; }}
  .banner h1 {{ margin:0 0 .5rem; font-size:28px; font-weight:800; }}
  .banner p {{ margin:0; opacity:.85; font-size:14px; }}
  .container {{ max-width:900px; margin:0 auto; padding:2rem; }}
  .kpis {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin-bottom:2rem; }}
  .kpi {{ background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:1rem; text-align:center; }}
  .kpi .n {{ font-size:32px; font-weight:800; color:var(--brand); }}
  .kpi .l {{ font-size:11px; text-transform:uppercase; color:var(--muted); letter-spacing:.06em; }}
  table {{ width:100%; border-collapse:collapse; background:var(--panel); border-radius:12px; overflow:hidden; border:1px solid var(--border); }}
  thead {{ background:var(--brand); color:#fff; }}
  th {{ padding:10px 14px; text-align:left; font-size:11px; text-transform:uppercase; letter-spacing:.04em; }}
  td {{ padding:8px 14px; border-bottom:1px solid var(--border); font-size:13px; }}
  tr:nth-child(even) {{ background:var(--bg); }}
  .footer {{ text-align:center; margin-top:2rem; font-size:12px; color:var(--muted); }}
  .footer strong {{ color:var(--brand); }}
</style>
</head>
<body>
<div class="banner">
  <h1>ArchPort Documentation Package</h1>
  <p>Enterprise Architecture Single Source Documentation System</p>
</div>
<div class="container">
  <div class="kpis">
    <div class="kpi"><div class="n">{counts.get("principles",0)}</div><div class="l">Principles</div></div>
    <div class="kpi"><div class="n">{counts.get("standards",0)}</div><div class="l">Standards</div></div>
    <div class="kpi"><div class="n">{counts.get("patterns",0)}</div><div class="l">Patterns</div></div>
  </div>
  <h2>Package Contents</h2>
  <table>
    <thead><tr><th>File</th><th>Type</th><th>Size</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <p class="footer">Generated {model.get("generated_at","")} by <strong>ArchPort Docs Studio</strong></p>
</div>
</body>
</html>"""


def build_sharepoint_package(
    ctx: BuildContext, model: Dict[str, Any], generated_docs: Iterable[Path],
) -> Dict[str, Any]:
    ensure_dir(ctx.sharepoint_dir)

    package_files_meta: List[Dict[str, str]] = []
    seen: set[str] = set()
    package_file_names: List[str] = []

    for src in [ctx.model_path, ctx.html_path, *generated_docs]:
        if not src.exists():
            continue
        src_key = str(src.resolve()).lower()
        if src_key in seen:
            continue
        seen.add(src_key)
        rel_name = src.name
        dest = ctx.sharepoint_dir / rel_name
        dest.write_bytes(src.read_bytes())
        package_file_names.append(rel_name)

        ext = src.suffix.lower()
        type_map = {
            ".json": "Data Model", ".html": "HTML Document",
            ".md": "Markdown Source", ".docx": "Word Document",
            ".pdf": "PDF Document", ".css": "Stylesheet",
        }
        file_size = src.stat().st_size
        size_str = f"{file_size / 1024:.1f} KB" if file_size < 1048576 else f"{file_size / 1048576:.1f} MB"
        file_hash = hashlib.sha256(src.read_bytes()).hexdigest()[:12]

        package_files_meta.append({
            "name": rel_name,
            "type": type_map.get(ext, "File"),
            "size": size_str,
            "hash": file_hash,
            "content_type": {
                ".html": "text/html", ".json": "application/json",
                ".md": "text/markdown", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".pdf": "application/pdf",
            }.get(ext, "application/octet-stream"),
        })

    readme_html = _build_readme_html(model, package_files_meta)
    readme_path = ctx.sharepoint_dir / "README.html"
    write_text(readme_path, readme_html)
    package_file_names.append("README.html")
    package_paths = [ctx.sharepoint_dir / n for n in package_file_names]
    bundle_hash_sha256 = compute_bundle_hash(package_paths)

    manifest = {
        "version": "v2",
        "generated_at": model.get("generated_at"),
        "package_type": "sharepoint_upload_bundle",
        "bundle_hash_sha256": bundle_hash_sha256,
        "site_title": "Architecture Principles Standards Patterns Hub",
        "files": package_file_names,
        "file_metadata": package_files_meta,
        "library_structure": {
            "root": "Enterprise Architecture",
            "folders": ["Principles", "Standards", "Patterns", "Templates", "Catalogs"],
        },
        "notes": [
            "Upload README.html as the landing page for the document library.",
            "Upload branded DOCX/PDF/HTML to the governed document library.",
            "Use model.v1.json for automation and downstream sync workflows.",
            "File hashes can be used for incremental/delta publishing.",
        ],
    }
    write_json(ctx.sharepoint_dir / "sharepoint_manifest.v1.json", manifest)
    return manifest


def build_context(cfg: Dict[str, Any]) -> BuildContext:
    out = cfg["outputs"]
    out_root = ROOT / out["root"]
    model_path = out_root / out["model_json"]
    html_path = out_root / out["site_html"]
    docs_dir = out_root / out["documents_dir"]
    sharepoint_dir = out_root / out["sharepoint_package_dir"]

    global_tpl_cfg = cfg.get("template_engine", {}).get("global_variables", {})
    tpl_cfg = cfg.get("template_engine", {})
    fragments_root = FRAGMENTS_DIR if FRAGMENTS_DIR.exists() else None
    chunks_root_cfg = str(tpl_cfg.get("chunks_root") or "docs/single_source/chunks")
    chunk_registry_cfg = str(tpl_cfg.get("chunk_registry_path") or "docs/single_source/chunks/registry/chunk_registry.v1.json")
    chunks_root = (ROOT / chunks_root_cfg).resolve()
    chunk_registry_path = (ROOT / chunk_registry_cfg).resolve()
    engine = TemplateEngine(
        global_config=global_tpl_cfg,
        fragments_root=fragments_root,
        chunks_root=chunks_root if chunks_root.exists() else None,
        chunk_registry_path=chunk_registry_path if chunk_registry_path.exists() else None,
    )

    return BuildContext(
        config=cfg, out_root=out_root, model_path=model_path,
        html_path=html_path, docs_dir=docs_dir, sharepoint_dir=sharepoint_dir,
        template_engine=engine,
    )


def _process_template_sources(ctx: BuildContext, md_targets: List[Path]) -> List[Path]:
    """Run the template engine over markdown files, resolving variables and includes.

    Returns the list of processed file paths (overwritten in place).
    """
    processed: List[Path] = []
    for md in md_targets:
        if not md.exists():
            continue
        try:
            resolved, meta = ctx.template_engine.process_file(md)
            fm_lines: List[str] = []
            if meta:
                fm_lines.append("---")
                for k, v in meta.items():
                    fm_lines.append(f"{k}: {v}")
                fm_lines.append("---")
                fm_lines.append("")
            write_text(md, "\n".join(fm_lines) + resolved)
            processed.append(md)
        except Exception:
            processed.append(md)
    return processed


def main() -> int:
    ap = argparse.ArgumentParser(description="Build single source documentation outputs")
    ap.add_argument("--config", type=str, default=str(CONFIG_PATH))
    ap.add_argument("--with-pandoc", action="store_true", help="Attempt DOCX/PDF/HTML exports with pandoc + branded templates")
    ap.add_argument(
        "--skip-quality-gate",
        action="store_true",
        help="Report content quality findings without failing the build (local authoring only)",
    )
    ap.add_argument(
        "--pdf-engine",
        type=str,
        default=None,
        help=(
            "CSS PDF engine pandoc should drive. Default: the first of "
            f"{', '.join(HTML_PDF_ENGINES)} found on PATH"
        ),
    )
    # Off by default so a checkout without the PDF engine still builds readable
    # local drafts; CI turns it on because a governance publish must not ship
    # documents that lost their branding.
    ap.add_argument(
        "--strict-exports",
        action="store_true",
        help="Fail the build when a requested pandoc export falls back to a Python exporter",
    )
    args = ap.parse_args()

    cfg = read_json(Path(args.config))
    ctx = build_context(cfg)
    ensure_dir(ctx.out_root)
    ensure_dir(ctx.docs_dir)

    print("[build] Building single-source model...")
    model = build_model(cfg)
    write_json(ctx.model_path, model)

    print("[build] Validating model schema and content quality...")
    validate_model_schema(model)
    policy = GovernancePolicy.from_mapping(cfg.get("governance"))
    quality = evaluate_model_quality(model, policy)
    quality_report_path = ctx.out_root / "quality_report.v1.json"
    write_json(quality_report_path, quality.to_dict())
    print(
        f"[build] Quality gate: {len(quality.errors)} error(s), "
        f"{len(quality.warnings)} warning(s) -> "
        f"{quality_report_path.relative_to(ROOT)}"
    )
    for finding in quality.errors[:20]:
        print(f"[build]   ERROR {finding.code}: {finding.message}")
    # Printed before the gate can exit, because the adoption position is the
    # thing an operator most needs to see and a failed build must not hide it.
    for line in render_adoption_report(quality.adoption):
        print(f"[build] {line}")
    if not quality.ok and not args.skip_quality_gate:
        print(
            "[build] Refusing to publish: the canonical model failed the content "
            "quality gate. Re-run with --skip-quality-gate to inspect outputs locally.",
            file=sys.stderr,
        )
        return 2

    src = cfg["source_of_truth"]
    individual_glob = src.get("standards_individual_glob", "")
    if individual_glob and model.get("standards"):
        csv_regen_path = ROOT / src.get("standards_catalog_csv_regen",
            src.get("standards_catalog_csv",
                     "docs/EAFoundations/Standards/standards_catalog.enterprise.v1.csv"))
        regenerate_csv_index(model["standards"], csv_regen_path)

    print("[build] Rendering HTML site...")
    html = render_html_site(model, cfg)
    write_text(ctx.html_path, html)

    print("[build] Rendering Markdown catalog...")
    catalog_md = render_markdown_catalog(model, cfg)
    catalog_md_path = ctx.docs_dir / "psp_catalog.v1.md"
    write_text(catalog_md_path, catalog_md)

    styled_templates = build_styled_templates(cfg)
    generated_docs: List[Path] = [ctx.model_path, ctx.html_path, catalog_md_path]
    for filename, content in styled_templates.items():
        path = ctx.docs_dir / filename
        write_text(path, content)
        generated_docs.append(path)

    md_targets = [catalog_md_path, *(ctx.docs_dir / name for name in styled_templates.keys())]

    print("[build] Running template engine (variable substitution + includes)...")
    _process_template_sources(ctx, md_targets)

    export_formats = tuple(cfg.get("export_profiles", {}).get("formats", ["docx", "html"]))
    print(f"[build] Exporting to: {', '.join(export_formats)}...")

    export_log: Dict[str, str] = {}
    for md in md_targets:
        conv = convert_markdown_exports(md, prefer_pandoc=args.with_pandoc, formats=export_formats)
        for fmt, result in conv.items():
            export_log[f"{md.name}->{fmt}"] = result
        for fmt in export_formats:
            suffix_map = {"docx": ".docx", "html": ".export.html", "pdf": ".pdf"}
            export_path = md.with_suffix(suffix_map.get(fmt, f".{fmt}"))
            if export_path.exists():
                generated_docs.append(export_path)

    if not args.with_pandoc:
        export_log["pandoc"] = "skip:not-requested (fallback exporters used)"

    print("[build] Building SharePoint package...")
    manifest = build_sharepoint_package(ctx, model, generated_docs)

    summary = {
        "ok": True,
        "generated_at": model.get("generated_at"),
        "source_commit": get_source_commit(),
        "counts": model.get("counts"),
        "paths": {
            "model_json": str(ctx.model_path.relative_to(ROOT)).replace("\\", "/"),
            "site_html": str(ctx.html_path.relative_to(ROOT)).replace("\\", "/"),
            "documents_dir": str(ctx.docs_dir.relative_to(ROOT)).replace("\\", "/"),
            "sharepoint_package_dir": str(ctx.sharepoint_dir.relative_to(ROOT)).replace("\\", "/"),
        },
        # The adoption headline, without the per-entity blocker list: that lives
        # in quality_report.v1.json, and duplicating it here would make two
        # artifacts that can disagree.
        "adoption": {
            "adopted_status": quality.adoption.get("policy", {}).get("adopted_status"),
            "adopted_standard_count": quality.adoption.get("adopted_standard_count"),
            "ready_to_adopt_count": quality.adoption.get("ready_to_adopt_count"),
            "blocked_standard_count": quality.adoption.get("blocked_standard_count"),
            "blocker_codes": quality.adoption.get("blocker_codes"),
            "collections": quality.adoption.get("collections"),
        },
        "export_formats": list(export_formats),
        "exports": export_log,
        "bundle_hash_sha256": str(manifest.get("bundle_hash_sha256") or ""),
        "sharepoint_manifest": manifest,
        "template_engine": "enabled",
    }

    write_json(ctx.out_root / "build_summary.v1.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

