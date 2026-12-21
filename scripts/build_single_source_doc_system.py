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
  python scripts\\build_single_source_doc_system.py --with-pandoc --strict-exports

Notes:
  - Pandoc with custom reference.docx / export.css / export_template.html is preferred.
  - Built-in Python fallbacks (python-docx, reportlab) are retained when pandoc is unavailable.
  - SharePoint output is generated as a branded upload-ready package + manifest.
  - PDF goes through a CSS paged-media engine (pagedjs-cli by default) so it is
    rendered from the same template and stylesheet as the HTML export. Install
    it with `npm install -g pagedjs-cli`; without it the PDF downgrades to a
    plain reportlab rendering, which the build reports loudly and which
    `--strict-exports` turns into a failure.
  - Which engine versions are governed is declared in
    docs/single_source/export_templates/export_toolchain.v1.json. The build
    looks for the declared PDF engine first, records declared and installed
    versions in build_summary.v1.json, and under --strict-exports refuses to
    publish a PDF rendered by an engine other than the pinned one.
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

#: This toolchain's own checkout: the package, the pinned export toolchain,
#: the diagram renderer and the default export templates.
TOOL_ROOT = Path(__file__).resolve().parent.parent

#: The governance repository being built. Every content, config and output
#: path resolves against it. It starts as the toolchain's checkout, which is
#: what a test importing this module sees; main() repoints it at the
#: governance repository it finds (see docs_studio_publish/governance_repo.py).
ROOT = TOOL_ROOT

# Importable without installing the package, so a bare checkout can still build.
# Done before the first first-party import because `template_engine` reads
# frontmatter through the package too, and one frontmatter parser is the point.
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from template_engine import TemplateEngine  # noqa: E402

from docs_studio_publish.diagrams import (  # noqa: E402
    ROUTE_FORMATS,
    DiagramRenderReport,
    DiagramRenderUnavailable,
    find_diagrams,
    render_diagrams,
    rewrite_markdown,
)
from docs_studio_publish.errors import ExportToolchainError  # noqa: E402
from docs_studio_publish import landscape  # noqa: E402
from docs_studio_publish.record_governance import REGISTER_PROBLEMS, RecordGovernance
from docs_studio_publish.governance_repo import (  # noqa: E402
    GovernanceRepoError,
    apply_manifest,
    describe as describe_governance_repo,
    find_governance_root,
    load_manifest,
)
from docs_studio_publish.lifecycle import GovernancePolicy, apply_status  # noqa: E402
from docs_studio_publish.model import MODEL_SCHEMA_VERSION, validate_model_schema  # noqa: E402
from docs_studio_publish.parsing import (  # noqa: E402
    _parse_frontmatter,
    parse_individual_principles,
    parse_individual_standards,
    parse_patterns,
    parse_principles_md,
    parse_standards_csv,
    short,
)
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

# The toolchain's default export templates. A governance repository that names
# its own (`paths.export_templates` in governance.yaml) replaces them for its
# build; see configure_export_templates.
EXPORT_TEMPLATES_DIR = TOOL_ROOT / "docs" / "single_source" / "export_templates"
FRAGMENTS_DIR = TOOL_ROOT / "docs" / "single_source" / "fragments"
REFERENCE_DOCX = EXPORT_TEMPLATES_DIR / "reference.docx"
EXPORT_CSS = EXPORT_TEMPLATES_DIR / "export.css"
EXPORT_HTML_TEMPLATE = EXPORT_TEMPLATES_DIR / "export_template.html"

# Where the build writes the standards table it regenerates from the documents,
# relative to the outputs root. Under the outputs because it is generated: a
# governance repository does not commit it.
REGENERATED_CATALOG_CSV = "catalog/standards_catalog.enterprise.v1.csv"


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


def regenerate_csv_index(standards: List[Dict[str, Any]], csv_path: Path) -> None:
    """Regenerate the enterprise CSV catalog from individual standard metadata."""
    fieldnames = [
        "standard_id", "title", "domain", "togaf_domain", "phase",
        "is_key_control", "default_severity", "status", "version",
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
                "is_key_control": str(s.get("is_key_control", False)).lower(),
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
    standards = parse_standards_csv(csv_path, root=ROOT)
    print(f"[build] Loaded {len(standards)} standards from CSV: {csv_path.name}")
    return standards


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def get_source_commit(root: Path | None = None) -> str:
    """The commit a checkout is at: the governance repository's by default."""
    try:
        proc = run_hidden(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root or ROOT),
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


def _manifest_rows(key: str) -> List[Dict[str, str]]:
    """The rows of a CSV the governance manifest names under `paths.<key>`."""
    if MANIFEST is None:
        return []
    path = MANIFEST.path(key)
    if path is None or not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [
            {k: (v or "").strip() for k, v in row.items() if k}
            for row in csv.DictReader(handle)
            if any((v or "").strip() for v in row.values())
        ]


def build_model(cfg: Dict[str, Any]) -> Dict[str, Any]:
    src = cfg["source_of_truth"]
    # The consolidated principles file and the standards CSV are fallbacks for a
    # repository with no individual documents. A governance repository read
    # through its manifest has the documents and configures neither.
    patterns_glob = src.get("patterns_glob", "")
    if not patterns_glob or not (ROOT / patterns_glob).parent.exists():
        raise SystemExit(f"[build] No patterns folder at {ROOT / (patterns_glob or '<unset>')}")

    principles_individual_glob = src.get("principles_individual_glob", "")
    if principles_individual_glob and list(ROOT.glob(principles_individual_glob)):
        principles = parse_individual_principles(principles_individual_glob, root=ROOT)
        print(f"[build] Loaded {len(principles)} principles from individual files")
    elif src.get("principles_markdown"):
        principles = parse_principles_md(ROOT / src["principles_markdown"])
        print(f"[build] Loaded {len(principles)} principles from consolidated markdown")
    else:
        raise SystemExit(f"[build] No principle documents match {principles_individual_glob!r} under {ROOT}")

    patterns = parse_patterns(patterns_glob, root=ROOT)

    individual_glob = src.get("standards_individual_glob", "")
    if individual_glob and list(ROOT.glob(individual_glob)):
        standards = parse_individual_standards(individual_glob, root=ROOT)
        print(f"[build] Loaded {len(standards)} standards from individual files")
    elif src.get("standards_catalog_csv"):
        standards = _standards_from_csv(ROOT / src["standards_catalog_csv"])
    else:
        raise SystemExit(f"[build] No standard documents match {individual_glob!r} under {ROOT}")

    # Normalized before anything reads the model, so every downstream consumer
    # sees one vocabulary and no target has to know that the inherited content
    # says `Active`. The authored value is kept in `status_declared`.
    policy = GovernancePolicy.from_mapping(cfg.get("governance"))
    for entity in (*principles, *standards, *patterns):
        apply_status(entity, policy)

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

    # Each record's board sign-off and the governance blocks it leaves out,
    # which the quality gate holds an in-force record to (record_governance),
    # and what in the sign-off register does not read, which fails the gate.
    governed: Dict[str, Any] = {"principles": principles, "standards": standards, "patterns": patterns}
    if MANIFEST is not None:
        RecordGovernance(MANIFEST).attach_all(governed)

    references = _manifest_rows("references")
    policy_register = _manifest_rows("policy_register")
    control_register = _manifest_rows("control_register")
    registers: Dict[str, Any] = {}
    if references:
        registers["references"] = references
    if policy_register:
        registers["policy_register"] = policy_register
    if control_register:
        registers["control_register"] = control_register
    if governed.get(REGISTER_PROBLEMS):
        registers[REGISTER_PROBLEMS] = governed[REGISTER_PROBLEMS]

    return {
        **registers,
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


# Engines that may be chosen automatically, ordered by fidelity to export.css,
# which is written against CSS Paged Media: `@page` margin boxes,
# `counter(pages)`, custom properties, grid and flexbox.
#   - pagedjs-cli polyfills the paged-media spec on top of Chromium, installs
#     from npm without admin rights, and needs no native libraries.
#   - prince renders the spec most completely but is not free for commercial use.
# wkhtmltopdf is deliberately absent: its Qt WebKit predates CSS custom
# properties, so every var() in export.css would resolve to nothing and the
# output would be unbranded. LaTeX engines are absent because they cannot
# consume the stylesheet at all, which would fork PDF branding away from HTML.
HTML_PDF_ENGINES: tuple[str, ...] = ("pagedjs-cli", "prince")

# Real engines that resolving on PATH does not prove are usable, so they are
# never selected automatically.
#
# WeasyPrint is the case, and it used to be in the list above. `pip install
# weasyprint` succeeds on Windows and puts a `weasyprint` executable on PATH,
# and the import then fails on GTK's `libgobject-2.0-0`, which pip cannot supply.
# A PATH search therefore selected an engine that could not run, and the build
# died with a native-library traceback instead of reporting that no PDF engine
# was installed. In a system whose design principle is that degradations must be
# legible, that is the wrong failure -- it names a symptom in someone else's
# library rather than the missing dependency.
#
# The engine is not rejected, only the guess is. WeasyPrint remains a good choice
# where GTK is genuinely present, and stays reachable by asking for it:
# DOCS_STUDIO_PDF_ENGINE=weasyprint, which resolve_pdf_engine honours ahead of
# the automatic list. An explicit request that fails names what the operator
# asked for, which is a legible failure. See ADR 0002.
OPT_IN_PDF_ENGINES: tuple[str, ...] = ("weasyprint",)

PDF_ENGINE_ENV_VAR = "DOCS_STUDIO_PDF_ENGINE"

PDF_ENGINE_INSTALL_HINT = "npm install -g pagedjs-cli"


def declared_pdf_engine_name() -> str | None:
    """The PDF engine the repository pins, or None if the declaration is unusable.

    Tolerant on purpose: this only decides which engine to look for first, and
    the build reports an unreadable declaration separately, once, with the
    reason. Raising here would make every caller -- including the pipeline's
    toolchain check -- fail with the wrong diagnosis.
    """
    try:
        return load_export_toolchain(TOOL_ROOT).pdf_engine.name
    except ExportToolchainError:
        return None


def pdf_engine_search_order() -> tuple[str, ...]:
    """Engines to try, declared one first.

    The declaration is the single source of truth for which renderer produces
    published PDFs, so PATH order must not silently outrank it. The remaining
    engines stay as fallbacks for a local checkout that has a different one
    installed; the build reports which engine actually ran either way.
    """
    declared = declared_pdf_engine_name()
    if not declared:
        return HTML_PDF_ENGINES
    return (declared, *(name for name in HTML_PDF_ENGINES if name != declared))


def resolve_pdf_engine(preferred: str | None = None) -> tuple[str | None, str | None]:
    """Return the (name, executable path) of the CSS PDF engine to use.

    An explicit preference is reported back even when it cannot be resolved, so
    the build names the engine the operator asked for instead of quietly
    substituting a different one.
    """
    requested = preferred or os.environ.get(PDF_ENGINE_ENV_VAR) or ""
    if requested:
        return requested, find_executable(requested)
    for name in pdf_engine_search_order():
        found = find_executable(name)
        if found:
            return name, found
    return None, None


# A browser-backed engine pays a cold Chromium start on the first document,
# which the old 120s budget could not absorb on a loaded agent.
PANDOC_TIMEOUT_SECONDS = 300
PDF_ENGINE_TIMEOUT_SECONDS = 300

# The markdown dialect source documents are read in: pandoc's own, plus one
# extension. The corpus writes a list directly under a bold label --
# `**Use this pattern when**` and a `- ` item on the very next line -- and
# pandoc's default reader requires a blank line before a list, so it read the
# label and every item as one paragraph and each export showed them run
# together. `lists_without_preceding_blankline` reads them the way the author,
# the authoring preview and CommonMark renderers such as GitHub's do.
#
# Named rather than left to pandoc's guess from the `.md` suffix, so the dialect
# is part of the argv this repository controls. Its cost is the other reading
# of the same rule: a wrapped paragraph line that happens to start with `- ` or
# `1. ` now starts a list. When the extension was added, every markdown file in
# the governance corpus was read both ways, and the only paragraphs that changed
# were a lead-in followed by the list its author wrote. An author who means a
# literal leading hyphen escapes it as `\-`.
PANDOC_MARKDOWN_READER = "markdown+lists_without_preceding_blankline"

# Drops a hard line break (two trailing spaces) left at the very end of a
# paragraph or list item, which Word draws as an empty line; a break between two
# lines of one paragraph is kept. The corpus has hundreds of these on list items,
# and the reader above turned more lines into list items. Part of the toolchain,
# not of the export templates a governance repository can replace, because it
# corrects how markdown is read rather than how a document is branded.
TRAILING_BREAK_FILTER = TOOL_ROOT / "scripts" / "pandoc_filters" / "drop_trailing_line_breaks.lua"


def pandoc_source_command(pandoc: str, source_md: Path, out_file: Path) -> List[str]:
    """The argv every pandoc export of source markdown starts from.

    One definition for the DOCX, the HTML and the PDF, so a reader flag or filter
    cannot reach one export and miss another. Input and output stay at argv[1]
    and argv[3], where the export tests read them.
    """
    return [
        pandoc,
        str(source_md),
        "-o",
        str(out_file),
        "--standalone",
        f"--from={PANDOC_MARKDOWN_READER}",
        f"--lua-filter={TRAILING_BREAK_FILTER}",
    ]


def branded_html_command(pandoc: str, source_md: Path, out_html: Path) -> List[str]:
    """The pandoc argv that renders the branded HTML.

    One definition, shared by the HTML export and the PDF, because the PDF is
    that HTML paginated. Two argv lists would let the branding of the two drift
    apart one flag at a time, which is the failure ADR 0001 exists to prevent.

    `--embed-resources` inlines `export.css`: the HTML export has to stand alone
    when a reader opens it from a document library, and the PDF engine renders
    the HTML in a separate process where a linked stylesheet path need not
    resolve.
    """
    cmd = pandoc_source_command(pandoc, source_md, out_html)
    if EXPORT_HTML_TEMPLATE.exists():
        cmd += [f"--template={EXPORT_HTML_TEMPLATE}"]
    if EXPORT_CSS.exists():
        cmd += [f"--css={EXPORT_CSS}"]
    cmd += ["--embed-resources", "--toc", "--toc-depth=3"]
    cmd += ["--metadata", "toc=true"]
    return cmd


def pdf_engine_command(
    engine_argv: Sequence[str],
    source_html: Path,
    out_pdf: Path,
    options: Sequence[str] = (),
) -> List[str]:
    """The argv for a CSS paged-media engine turning one HTML file into one PDF.

    This is pandoc's own call, observed rather than guessed: pandoc invokes an
    HTML PDF engine as `engine <input.html> -o <output.pdf>` and passes nothing
    else, which is why taking the invocation over does not change the output.
    `options` go before the input, and are what this build adds to that call:
    see `pdf_engine_options`.
    """
    return [*engine_argv, *options, str(source_html), "-o", str(out_pdf)]


def pdf_engine_options(engine_name: str) -> List[str]:
    """What this build adds to the engine's call, beyond what pandoc passed.

    One script, for pagedjs-cli only: it marks the pages paged.js laid out on
    the named page `wide`, so `landscape.rotate_wide_pages` can set /Rotate on
    them afterwards. It adds nothing to a page and is inert in a document with no
    wide page. Other engines print mixed sheet sizes themselves, or take no such
    script.
    """
    if engine_name == "pagedjs-cli" and landscape.WIDE_PAGE_SCRIPT.is_file():
        return ["--additional-script", str(landscape.WIDE_PAGE_SCRIPT)]
    return []


def turn_wide_pages_upright(out_pdf: Path) -> None:
    """Set /Rotate on the PDF's landscape pages, saying what it did or why not.

    Never fails the export: a page left turned on its sheet reads sideways, which
    is the template's own fallback, and the PDF is otherwise complete.
    """
    if not out_pdf.is_file():
        return
    try:
        turned = landscape.rotate_wide_pages(out_pdf)
    except landscape.LandscapeUnavailable as exc:
        print(
            f"[build] PDF: {out_pdf.name}: landscape pages left turned on the portrait sheet "
            f"(pypdf is not installed: {exc})",
            file=sys.stderr,
        )
        return
    except Exception as exc:  # noqa: BLE001 - a PDF pypdf cannot read is reported, not fatal
        print(
            f"[build] PDF: {out_pdf.name}: landscape pages not turned upright: "
            f"{type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return
    if turned:
        pages = ", ".join(str(index + 1) for index in turned)
        print(f"[build] PDF: {out_pdf.name}: landscape page(s) {pages} set upright (/Rotate 90)")


def render_pdf_via_engine(
    pandoc: str,
    source_md: Path,
    out_pdf: Path,
    engine_name: str,
    engine_path: str,
    metadata: Dict[str, str] | None = None,
) -> str:
    """Render markdown to PDF in two steps this process controls both of.

    Pandoc can do both steps itself through `--pdf-engine`, and did. The problem
    is the second one. On Windows the engine is an npm batch shim, so pandoc's
    child is `cmd.exe`, spawned with whatever creation flags pandoc chooses; no
    flag this repository sets reaches it. Running the engine here puts it back
    inside `run_hidden`, and `resolve_launch_argv` unwraps the shim to a direct
    `node` call so no command interpreter is started at all.

    The PDF is unaffected: the engine is handed the same branded HTML and the
    same argv pandoc was observed to hand it.
    """
    stage = "html"
    try:
        with tempfile.TemporaryDirectory(prefix="docs-studio-pdf-") as tmp:
            # Temporary rather than written beside the PDF: an intermediate file
            # in the documents directory would be published by the package
            # builder and hashed into the fingerprint as if it were an export.
            source_html = Path(tmp) / f"{source_md.stem}.html"
            cmd = branded_html_command(pandoc, source_md, source_html)
            for key, value in (metadata or {}).items():
                cmd += ["--metadata", f"{key}={value}"]
            run_hidden(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                timeout=PANDOC_TIMEOUT_SECONDS,
            )

            stage = "engine"
            run_hidden(
                pdf_engine_command(
                    resolve_launch_argv(engine_path),
                    source_html,
                    out_pdf,
                    pdf_engine_options(engine_name),
                ),
                check=True,
                capture_output=True,
                text=True,
                timeout=PDF_ENGINE_TIMEOUT_SECONDS,
            )
            turn_wide_pages_upright(out_pdf)
    except FileNotFoundError:
        if stage == "html":
            return "skip:pdf:pandoc-not-found"
        return f"error:pdf:engine-not-found:{engine_name}"
    except subprocess.TimeoutExpired:
        return f"error:pdf:timeout:{stage}"
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()[:300]
        return f"error:pdf:pandoc:{engine_name}:{stage}:{detail}"
    return f"ok:pdf:pandoc:{engine_name}"


def branded_pandoc_export(
    source_md: Path,
    out_file: Path,
    fmt: str,
    metadata: Dict[str, str] | None = None,
    pdf_engine: str | None = None,
) -> str:
    """Run pandoc with branded templates for the given format.

    fmt: 'docx', 'html', or 'pdf'

    The result string names the route taken -- `ok:pdf:pandoc:pagedjs-cli` or
    `ok:pdf:fallback` -- so a caller can tell a branded export from a downgraded
    one without re-deriving it. `pandoc:pagedjs-cli` still describes the PDF
    accurately: pandoc converts the markdown and pagedjs-cli paginates it. What
    changed is only which process spawns the engine.
    """
    pandoc = shutil.which("pandoc")
    if not pandoc:
        return "skip:no-pandoc"

    ensure_dir(out_file.parent)

    if fmt == "pdf":
        engine_name, engine_path = resolve_pdf_engine(pdf_engine)
        if not engine_path:
            # Named rather than attempted, so a build without the engine reports
            # which engine it wanted instead of an opaque conversion failure.
            return f"skip:pdf:no-engine:{engine_name or '|'.join(HTML_PDF_ENGINES)}"
        return render_pdf_via_engine(
            pandoc, source_md, out_file, engine_name, engine_path, metadata
        )

    if fmt == "html":
        cmd = branded_html_command(pandoc, source_md, out_file)
    else:
        cmd = pandoc_source_command(pandoc, source_md, out_file)
        if fmt == "docx" and REFERENCE_DOCX.exists():
            cmd += [f"--reference-doc={REFERENCE_DOCX}"]
            cmd += ["--toc", "--toc-depth=3"]

    if metadata:
        for k, v in metadata.items():
            cmd += ["--metadata", f"{k}={v}"]

    try:
        run_hidden(cmd, check=True, capture_output=True, text=True, timeout=PANDOC_TIMEOUT_SECONDS)
    except FileNotFoundError:
        return f"skip:{fmt}:pandoc-not-found"
    except subprocess.TimeoutExpired:
        return f"error:{fmt}:timeout"
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()[:300]
        return f"error:{fmt}:pandoc:{detail}"
    if fmt == "docx":
        problem = finish_landscape_sections(out_file)
        if problem:
            return f"error:docx:landscape:{problem}"
    return f"ok:{fmt}:pandoc"


def finish_landscape_sections(out_docx: Path) -> str:
    """Complete the landscape sections a wide diagram asked for; "" when all is well.

    Pandoc writes the section breaks the diagram route put in the markdown, but
    caps the drawing at the portrait column and leaves the running header and
    footer on the last section only. `landscape.fit_landscape_sections` fixes
    both. A DOCX without a section break is not opened for writing.

    A failure is an export error rather than a warning: the document would print
    its first pages without their header and the drawing at portrait size.
    """
    if not out_docx.is_file():
        return ""
    try:
        fit = landscape.fit_landscape_sections(out_docx)
    except Exception as exc:  # noqa: BLE001 - reported as the export's result
        return f"{type(exc).__name__}: {exc}"[:300]
    if fit.landscape_sections:
        print(
            f"[build] DOCX: {out_docx.name}: {fit.landscape_sections} landscape section(s), "
            f"{fit.drawings_fitted} drawing(s) fitted to the landscape page"
        )
    return ""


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
        text = source_md.read_text(encoding="utf-8")
        meta, _ = _parse_frontmatter(text)
        return {k: str(v) for k, v in meta.items() if v}
    except Exception:
        return {}


# The authored collections whose own markdown is published as a document, mapped
# to the key in `source_of_truth` that finds them. The glob itself is not repeated
# here: the build must not hold a second opinion about where the patterns live.
SOURCE_DOCUMENT_GLOB_KEYS: Dict[str, str] = {
    "patterns": "patterns_glob",
    "standards": "standards_individual_glob",
    "principles": "principles_individual_glob",
}


def collect_source_documents(cfg: Dict[str, Any]) -> List[Path]:
    """The authored markdown files configured to be published as documents.

    The catalog and the styled templates are generated, so the build has always
    owned their text. These are not: they are what an author wrote, published as
    the document a reader receives. The patterns are here because that is where the
    architecture diagrams are, and a diagram is the part of a pattern that a reader
    needs most and that a generated summary cannot carry.
    """
    profiles = cfg.get("export_profiles") or {}
    requested = profiles.get("include_source_documents") or []
    src = cfg.get("source_of_truth") or {}
    found: List[Path] = []
    for collection in requested:
        key = SOURCE_DOCUMENT_GLOB_KEYS.get(str(collection))
        pattern = src.get(key) if key else None
        if not pattern:
            print(
                f"[build] Source documents: no glob configured for {collection!r}; skipping.",
                file=sys.stderr,
            )
            continue
        found.extend(sorted(ROOT.glob(pattern)))
    return found


_FENCE_RE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.M | re.S)


def resolve_outside_fences(engine: TemplateEngine, text: str, base_dir: Path) -> str:
    """The document with its chunk placements, includes and variables resolved,
    everywhere but inside code fences.

    An authored document places shared governance blocks (its classification,
    version control and approval records) like any other, so the published copy
    shows them rather than the directives. The fences are left exactly as
    written: a mermaid diagram or a code sample is not a template, and running a
    substitution pass over one is a way to corrupt it.
    """
    _, meta = engine.process_text(text, source_dir=base_dir)
    out: List[str] = []
    last = 0
    for fence in _FENCE_RE.finditer(text):
        out.append(_resolve_prose(engine, text[last:fence.start()], base_dir, meta))
        out.append(fence.group(0))
        last = fence.end()
    out.append(_resolve_prose(engine, text[last:], base_dir, meta))
    return "".join(out)


def _resolve_prose(engine: TemplateEngine, text: str, base_dir: Path, meta: Dict[str, Any]) -> str:
    if "{{" not in text:
        return text
    text = engine._resolve_chunks(text, base_dir, depth=0)
    text = engine._resolve_includes(text, base_dir, depth=0)
    return engine._substitute_variables(text, meta)


def publish_source_documents(ctx: BuildContext, cfg: Dict[str, Any]) -> List[Path]:
    """Copy the authored documents into the documents directory, and return them.

    Copied rather than exported in place because everything downstream -- the
    template engine, the diagram rewrite, the exporters, the package builder --
    works on the documents directory, and because an authored source under
    `DocsStudio/` must not be rewritten by a build. The copy keeps its fences: it is
    the published markdown, and `render_sha256` covers it, so an author editing a
    diagram moves the digest through the text they actually edited.
    """
    published: List[Path] = []
    for source in collect_source_documents(cfg):
        target = ctx.docs_dir / source.name
        # utf-8-sig: a byte-order mark is how the source was saved, not part of the document.
        write_text(target, resolve_outside_fences(ctx.template_engine, source.read_text(encoding="utf-8-sig"),
                                                  source.parent))
        published.append(target)
    if published:
        print(f"[build] Publishing {len(published)} authored source document(s).")
    return published


@dataclass
class DiagramStage:
    """The rendered diagrams, and which markdown each export route should read."""

    report: DiagramRenderReport = field(default_factory=DiagramRenderReport)
    # document -> format -> the rewritten markdown to convert from
    sources: Dict[Path, Dict[str, Path]] = field(default_factory=dict)
    # document -> the formats whose diagrams could not be embedded
    unrendered: Dict[Path, List[str]] = field(default_factory=dict)
    documents_with_diagrams: int = 0
    diagram_count: int = 0
    unavailable: str = ""

    @property
    def degraded(self) -> bool:
        return bool(self.unavailable) or bool(self.unrendered) or not self.report.ok

    def formats_missing(self, document: Path) -> List[str]:
        return self.unrendered.get(document, [])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "documents_with_diagrams": self.documents_with_diagrams,
            "diagrams": self.diagram_count,
            "unavailable": self.unavailable,
            "unrendered": {
                path.name: formats for path, formats in sorted(self.unrendered.items())
            },
            **self.report.to_dict(),
        }


def prepare_diagrams(
    md_targets: Sequence[Path],
    *,
    formats: Sequence[str],
    asset_dir: Path,
    work_dir: Path,
) -> DiagramStage:
    """Render every diagram once, then write one rewritten markdown per route.

    Once, not once per route: a diagram needed as both a vector and a raster is two
    renders, and a diagram needed by the PDF and the HTML is one, because both
    embed the same SVG. All of it happens in a single `node` process with a single
    browser, which is what keeps a twenty-five diagram corpus off the critical path
    and keeps console windows off the screen.

    A renderer that is not installed is reported rather than raised. The caller
    decides what that costs, because the answer differs: a local draft build should
    still produce readable documents, and `--strict-exports` must refuse.
    """
    stage = DiagramStage()
    wanted = [fmt for fmt in formats if fmt in ROUTE_FORMATS]
    blocks_by_document = {
        md: find_diagrams(md.read_text(encoding="utf-8"), document=md.name)
        for md in md_targets
        if md.is_file()
    }
    blocks_by_document = {md: blocks for md, blocks in blocks_by_document.items() if blocks}
    if not blocks_by_document or not wanted:
        return stage

    stage.documents_with_diagrams = len(blocks_by_document)
    stage.diagram_count = sum(len(blocks) for blocks in blocks_by_document.values())
    every_block = [block for blocks in blocks_by_document.values() for block in blocks]
    asset_formats = {ROUTE_FORMATS[fmt] for fmt in wanted}
    # The DOCX embeds the PNG, but whether a diagram gets a landscape section is
    # decided on the SVG's size, as the governance template decides it for the
    # PDF. A build that exports the PDF or HTML renders it anyway.
    if "docx" in wanted:
        asset_formats.add("svg")
    asset_formats = sorted(asset_formats)

    print(
        f"[build] Rendering {stage.diagram_count} diagram(s) from "
        f"{stage.documents_with_diagrams} document(s) as {', '.join(asset_formats)}..."
    )
    try:
        stage.report = render_diagrams(
            every_block, out_dir=asset_dir, formats=asset_formats, repo_root=TOOL_ROOT
        )
    except DiagramRenderUnavailable as exc:
        stage.unavailable = exc.message
        stage.unrendered = {md: list(wanted) for md in blocks_by_document}
        print(f"[build] Diagram rendering unavailable: {exc.message}", file=sys.stderr)
        return stage

    for md, blocks in blocks_by_document.items():
        text = md.read_text(encoding="utf-8")
        for fmt in wanted:
            rewritten, missing = rewrite_markdown(
                text, blocks, stage.report, fmt=ROUTE_FORMATS[fmt]
            )
            if missing:
                stage.unrendered.setdefault(md, []).append(fmt)
                continue
            # One file per (document, route). Named for both so a build that
            # produced a wrong-looking DOCX leaves the exact markdown pandoc read.
            target = work_dir / fmt / md.name
            write_text(target, rewritten)
            stage.sources.setdefault(md, {})[fmt] = target
    return stage


# The route recorded for a document exported with its fences intact. A distinct
# route rather than a flavour of `pandoc`, because `summarize_export_routes` treats
# anything that is not `pandoc` as degraded and that is exactly what this is: the
# branding survived, the diagrams did not.
DIAGRAMS_UNRENDERED_ROUTE = "diagrams-unrendered"
DIAGRAM_INSTALL_HINT = "npm ci  (at the repository root; see package.json)"


def apply_diagram_route(result: str, fmt: str, *, unrendered: bool) -> str:
    """Rename a successful export whose diagrams did not make it into the document.

    A DOCX that pandoc branded perfectly and that shows a reader twenty lines of
    `flowchart LR` is not a successful export of a document with diagrams in it, and
    a gate that reads it as one is the failure this stage exists to remove.
    """
    if not unrendered or not result.startswith("ok:"):
        return result
    return f"ok:{fmt}:{DIAGRAMS_UNRENDERED_ROUTE}"


def render_diagram_report(stage: DiagramStage) -> List[str]:
    """The build-log lines describing what the diagram stage did."""
    if not stage.documents_with_diagrams:
        return []
    report = stage.report
    lines = [
        f"Diagrams: {stage.diagram_count} in {stage.documents_with_diagrams} document(s); "
        f"{report.rendered} rendered, {report.reused} reused from cache"
        + (f", mermaid-cli {report.renderer_version}" if report.renderer_version else "")
        + (f", {report.seconds:.1f}s" if report.seconds else "")
    ]
    if stage.unavailable:
        lines.append(f"Diagrams: NOT RENDERED -- {stage.unavailable}")
    for failure in report.failures:
        lines.append(
            f"Diagrams: FAILED {failure['name']} ({failure['format']}): {failure['error']}"
        )
    for document, formats in sorted(stage.unrendered.items()):
        lines.append(
            f"Diagrams: {document.name} exports {', '.join(formats)} with diagram source "
            "as a code block, not as a picture"
        )
    return lines


EXPORT_SUFFIXES: Dict[str, str] = {"docx": ".docx", "html": ".export.html", "pdf": ".pdf"}


def export_path_for(source_md: Path, fmt: str) -> Path:
    return source_md.with_suffix(EXPORT_SUFFIXES.get(fmt, f".{fmt}"))


def convert_markdown_exports(
    source_md: Path,
    prefer_pandoc: bool = True,
    formats: tuple[str, ...] = ("docx", "html", "pdf"),
    pdf_engine: str | None = None,
    sources: Dict[str, Path] | None = None,
) -> Dict[str, str]:
    """Convert a markdown file to branded DOCX, HTML, and/or PDF.

    `sources` lets one document be converted from a different markdown per format.
    The routes need that: a DOCX embeds a raster of each diagram and an HTML or PDF
    embeds the vector, so the three are built from three rewritten copies of the
    same document. Output paths stay derived from `source_md` regardless, so a copy
    in a working directory cannot drag the published filenames along with it.
    """
    results: Dict[str, str] = {}
    meta = _extract_metadata_for_pandoc(source_md) if prefer_pandoc else {}

    for fmt in formats:
        out_path = export_path_for(source_md, fmt)
        input_md = (sources or {}).get(fmt, source_md)

        res = "skip:not-run"
        if prefer_pandoc:
            res = branded_pandoc_export(
                input_md, out_path, fmt, metadata=meta, pdf_engine=pdf_engine
            )

        if not res.startswith("ok:"):
            if fmt == "docx":
                out_path = source_md.with_suffix(".docx")
                res = fallback_docx_convert(source_md, out_path)
            elif fmt == "pdf":
                out_path = source_md.with_suffix(".pdf")
                res = fallback_pdf_convert(source_md, out_path)

        results[fmt] = res

    return results


def classify_export_result(result: str) -> Dict[str, Any]:
    """Split one raw export result string into its status, route and engine.

    The result strings are the build's record of how each document was produced.
    Parsing them in one place stops the build log, the summary artifact and the
    strict-mode gate from disagreeing about what counts as a fallback.
    """
    parts = result.split(":")
    status = parts[0]
    if status != "ok":
        return {"status": status, "route": status, "engine": None, "detail": result}
    route = parts[2] if len(parts) > 2 and parts[2] else "unknown"
    engine = parts[3] if len(parts) > 3 and parts[3] else None
    return {"status": "ok", "route": route, "engine": engine, "detail": result}


def summarize_export_routes(
    export_log: Dict[str, str], *, pandoc_requested: bool
) -> Dict[str, Any]:
    """Aggregate per-document export results into an auditable per-format view.

    A format is degraded only when pandoc was actually requested: without
    `--with-pandoc` the Python exporters are the intended route, not a downgrade.
    """
    by_format: Dict[str, Dict[str, Any]] = {}
    for key, result in sorted(export_log.items()):
        if "->" not in key:
            continue
        fmt = key.split("->", 1)[1]
        info = classify_export_result(result)
        entry = by_format.setdefault(
            fmt,
            {"documents": 0, "routes": {}, "engines": [], "downgraded_detail": None},
        )
        entry["documents"] += 1
        entry["routes"][info["route"]] = entry["routes"].get(info["route"], 0) + 1
        if info["engine"] and info["engine"] not in entry["engines"]:
            entry["engines"].append(info["engine"])
        if info["route"] != "pandoc" and entry["downgraded_detail"] is None:
            entry["downgraded_detail"] = info["detail"]

    degraded: List[str] = []
    for fmt, entry in by_format.items():
        routes = entry["routes"]
        if len(routes) == 1:
            entry["route"] = next(iter(routes))
        else:
            entry["route"] = "mixed"
        entry["engine"] = entry["engines"][0] if len(entry["engines"]) == 1 else None
        if pandoc_requested and entry["route"] != "pandoc":
            degraded.append(fmt)

    return {
        "pandoc_requested": pandoc_requested,
        "by_format": by_format,
        "degraded": bool(degraded),
        "degraded_formats": sorted(degraded),
    }


def render_export_route_report(routes: Dict[str, Any], *, strict: bool) -> List[str]:
    """Build the export-route lines for the build log.

    Returned rather than printed so the wording stays testable without capturing
    stdout, and so a downgrade always reports which format lost its branding.
    """
    lines: List[str] = []
    by_format = routes.get("by_format") or {}
    described = ", ".join(
        f"{fmt}={entry['route']}" + (f":{entry['engine']}" if entry.get("engine") else "")
        for fmt, entry in sorted(by_format.items())
    )
    lines.append(f"Export routes: {described or 'none'}")
    if not routes.get("degraded"):
        return lines

    taken = {
        route for fmt in routes["degraded_formats"] for route in by_format[fmt]["routes"]
    }
    bar = "=" * 68
    lines.append(bar)
    lines.append("WARNING: a requested branded export did not take its governed route.")
    for fmt in routes["degraded_formats"]:
        entry = by_format[fmt]
        counts = ", ".join(f"{n} x {route}" for route, n in sorted(entry["routes"].items()))
        lines.append(f"  {fmt}: {counts} across {entry['documents']} document(s)")
        if entry.get("downgraded_detail"):
            lines.append(f"    reason: {entry['downgraded_detail']}")
    if "pdf" in routes["degraded_formats"]:
        lines.append(f"  Install the CSS PDF engine:  {PDF_ENGINE_INSTALL_HINT}")
    if "fallback" in taken:
        lines.append("  Fallback documents carry plain unstyled text and are not fit")
        lines.append("  for governance publication.")
    if DIAGRAMS_UNRENDERED_ROUTE in taken:
        lines.append("  A document exported this way shows its diagrams as mermaid source")
        lines.append("  in a code block, which is not a diagram.")
        lines.append(f"  Install the diagram renderer:  {DIAGRAM_INSTALL_HINT}")
    lines.append(
        "  Build will FAIL: --strict-exports is set."
        if strict
        else "  Pass --strict-exports to turn this into a build failure."
    )
    lines.append(bar)
    return lines


def describe_export_toolchain(
    *, resolved_pdf_engine: str | None, verify: bool
) -> tuple[Dict[str, Any], List[str]]:
    """Record the pinned renderers next to the ones that actually rendered.

    Two different questions, and the artifact answers both. The declaration says
    which engine versions the published look was reviewed against, and
    `presentation_sha256` covers it so changing it needs approval. The observed
    versions say what this machine really ran, which is the evidence an auditor
    needs to believe the digest meant anything.

    Returns the record and the roles whose drift should block a strict build. A
    version that could not be probed is never blocking: "npm is not installed"
    and "the wrong renderer is installed" are different findings.
    """
    try:
        toolchain = load_export_toolchain(TOOL_ROOT)
    except ExportToolchainError as exc:
        return {"ok": False, "verified": False, "error": exc.to_dict()}, ["declaration"]

    if not verify:
        # Nothing to compare against: without --with-pandoc the Python exporters
        # produced the documents and neither pinned engine ran.
        return {
            "declaration": toolchain.to_dict(),
            "engines": {},
            "ok": True,
            "verified": False,
            "reason": "engines-not-used",
        }, []

    evaluation = evaluate_export_toolchain(
        toolchain, resolved_pdf_engine=resolved_pdf_engine
    )
    # The document engine is reported but not blocking: the pipeline installs
    # pandoc through chocolatey onto an image that may already carry its own
    # copy, and a hosted-image change is not a reason to fail a governance build
    # that is otherwise rendering the reviewed content.
    blocking = [role for role in evaluation["drifted"] if role.startswith("pdf")]
    return evaluation, blocking


def _build_readme_html(model: Dict[str, Any], package_files: List[Dict[str, str]]) -> str:
    """Generate a branded README.html landing page for the SharePoint package.

    Every fact rendered here has to be reproducible, because this page is one of
    the text files covered by `render_sha256` and that digest decides whether a
    pull request needs governance approval. File sizes are therefore absent:
    Chromium writes PDFs that differ by a few bytes between two builds of
    identical content, and pandoc's DOCX differs by one, so a size printed here
    flipped whenever the rounded value crossed a boundary and demanded approval
    for a build that published the same words. Per-file sizes are still recorded
    in sharepoint_manifest.v1.json, which the fingerprint excludes for exactly
    that reason.

    The page also fetches nothing. It used to `@import` Inter from
    fonts.googleapis.com, which made every view of a governance document library
    in the organization's tenant an outbound call to a third party from an internal
    compliance surface -- and one that many corporate content-security policies
    block, so the page would have arrived unstyled in exactly the tenant it was
    written for. The font stack is now the system stack `export_template.html`
    already falls back to. Nothing else in the package reaches an external origin;
    `ReadmeReachesNoThirdPartyTest` holds that for whatever the build adds next.

    Note that everything written below travels into the published bytes, comments
    included, so the reasoning lives here rather than in the style block.
    """
    counts = model.get("counts", {})
    rows = "\n".join(
        f'<tr><td>{f["name"]}</td><td>{f["type"]}</td></tr>'
        for f in package_files
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Documentation Package</title>
<style>
  /* Self-contained: no webfont, no script, no external reference. */
  :root {{ --brand:#1e3a8a; --text:#0b1220; --muted:#5a677a; --border:#dde3ec; --bg:#f6f7f9; --panel:#fff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:'Segoe UI',system-ui,-apple-system,sans-serif; color:var(--text); background:var(--bg); }}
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
  <h1>Documentation Package</h1>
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
    <thead><tr><th>File</th><th>Type</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
  <p class="footer">Generated {model.get("generated_at","")} by <strong>docs-studio-publish</strong></p>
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
        # Manifest-only. Both of these describe bytes that are not reproducible
        # across builds, so they must not reach README.html or any other file
        # inside render_sha256's coverage.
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
    fragments_cfg = tpl_cfg.get("fragments_root")
    fragments_dir = (ROOT / fragments_cfg).resolve() if fragments_cfg else FRAGMENTS_DIR
    fragments_root = fragments_dir if fragments_dir.exists() else None
    chunks_root_cfg = str(tpl_cfg.get("chunks_root") or "chunks")
    chunk_registry_cfg = str(tpl_cfg.get("chunk_registry_path") or "chunks/registry/chunk_registry.v1.json")
    chunks_root = (ROOT / chunks_root_cfg).resolve()
    chunk_registry_path = (ROOT / chunk_registry_cfg).resolve()
    engine = TemplateEngine(
        global_config=global_tpl_cfg,
        fragments_root=fragments_root,
        chunks_root=chunks_root if chunks_root.exists() else None,
        chunk_registry_path=chunk_registry_path if chunk_registry_path.exists() else None,
        # Everything this engine writes is read by pandoc as markdown, where a
        # value such as `<YOUR_ORG>` would be taken for an HTML tag and dropped.
        escape_values=True,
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


def configure_export_templates(cfg: Dict[str, Any]) -> List[str]:
    """Point the exporters at the governance repository's branded templates.

    Each template the build config names, and that exists, replaces the
    toolchain's default; one it does not name keeps the default. Returns a line
    per template saying which was used, for the build log.
    """
    global REFERENCE_DOCX, EXPORT_CSS, EXPORT_HTML_TEMPLATE
    configured = (cfg.get("export_profiles") or {}).get("templates") or {}
    chosen = {
        "reference_docx": REFERENCE_DOCX,
        "export_css": EXPORT_CSS,
        "export_html_template": EXPORT_HTML_TEMPLATE,
    }
    lines = []
    for key in chosen:
        rel = configured.get(key)
        candidate = (ROOT / rel) if rel else None
        if candidate is not None and candidate.is_file():
            chosen[key] = candidate
            lines.append(f"{key}: {rel} (governance repository)")
        else:
            lines.append(f"{key}: toolchain default")
    REFERENCE_DOCX = chosen["reference_docx"]
    EXPORT_CSS = chosen["export_css"]
    EXPORT_HTML_TEMPLATE = chosen["export_html_template"]
    return lines


#: The governance repository's manifest, once main() has found it.
MANIFEST = None


def derived_text_problems() -> List[str]:
    """Derived text in the governance repository that no longer matches its facts.

    A standard that tells its reader no pattern satisfies it, while every
    catalog says one does, is a published contradiction; the gate treats it
    like any other. `python -m docs_studio_publish.cli derive` rewrites it.
    """
    if MANIFEST is None:
        return []
    from docs_studio_publish.derive import derive_repository, reference_problems

    from docs_studio_publish.governance.board import index_report

    stale = [f"{c.path} ({', '.join(c.sections)})" for c in derive_repository(MANIFEST, write=False)]
    index = index_report(MANIFEST.root, check=True)
    # The index other repositories read (terrane through its pin) is written
    # by this toolchain; a stale one would tell them something the documents
    # no longer say.
    index_problems = [] if index["exit_code"] == 0 else [
        f"{line} (run docs-studio-publish index)" for line in index["report"] if not line.startswith("note:")]
    return stale + reference_problems(MANIFEST) + index_problems


def resolve_build_config(config_arg: str | None, governance_root_arg: str | None) -> Dict[str, Any]:
    """Find the governance repository, point ROOT at it, and return its config.

    The publish config holds publishing settings; the manifest supplies the
    content paths, export templates and document variables (apply_manifest).
    A config with no governance repository around it is read as written, with
    its paths relative to this toolchain's checkout.
    """
    global ROOT
    start = Path(config_arg).resolve().parent if config_arg else None
    gov_root = find_governance_root(governance_root_arg, start=start)
    if gov_root is None:
        if not config_arg:
            raise GovernanceRepoError(
                "no governance repository found: pass --governance-root, set "
                "DOCS_STUDIO_GOVERNANCE_ROOT, or run from inside one (a folder with governance.yaml)"
            )
        return read_json(Path(config_arg))
    global MANIFEST
    manifest = load_manifest(gov_root)
    MANIFEST = manifest
    ROOT = gov_root
    config_path = Path(config_arg) if config_arg else manifest.publish_config
    print(f"[build] Governance repository: {describe_governance_repo(manifest)}")
    return apply_manifest(read_json(config_path), manifest)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build single source documentation outputs")
    ap.add_argument(
        "--governance-root",
        type=str,
        default=None,
        help=(
            "The governance repository to build (a folder with governance.yaml). "
            "Default: DOCS_STUDIO_GOVERNANCE_ROOT, else the one around --config or the working directory"
        ),
    )
    ap.add_argument(
        "--config",
        type=str,
        default=None,
        help="The publish config. Default: the one governance.yaml names (paths.publish_config)",
    )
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

    try:
        cfg = resolve_build_config(args.config, args.governance_root)
    except GovernanceRepoError as exc:
        print(f"[build] {exc}", file=sys.stderr)
        return 4
    for line in configure_export_templates(cfg):
        print(f"[build] Export template {line}")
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
    stale = derived_text_problems()
    if stale:
        print(f"[build] Derived text is stale in {len(stale)} file(s):")
        for line in stale[:20]:
            print(f"[build]   ERROR derived_text.stale: {line}")
        print("[build] Rewrite it with: python -m docs_studio_publish.cli derive --governance-root <repository>")
    if (not quality.ok or stale) and not args.skip_quality_gate:
        print(
            "[build] Refusing to publish: the canonical model failed the content "
            "quality gate. Re-run with --skip-quality-gate to inspect outputs locally.",
            file=sys.stderr,
        )
        return 2

    src = cfg["source_of_truth"]
    individual_glob = src.get("standards_individual_glob", "")
    if individual_glob and model.get("standards"):
        # Written beside the model unless a config still names a committed
        # location for it, which only a repository that keeps one does.
        regen_rel = src.get("standards_catalog_csv_regen") or src.get("standards_catalog_csv")
        csv_regen_path = (ROOT / regen_rel) if regen_rel else (ctx.out_root / REGENERATED_CATALOG_CSV)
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

    # After the template engine, deliberately. These are authored documents rather
    # than templates: there is nothing in them to substitute, and running a
    # substitution pass over a mermaid fence is a way to corrupt one.
    source_documents = publish_source_documents(ctx, cfg)
    md_targets.extend(source_documents)
    generated_docs.extend(source_documents)

    export_formats = tuple(cfg.get("export_profiles", {}).get("formats", ["docx", "html"]))
    print(f"[build] Exporting to: {', '.join(export_formats)}...")

    # Only for a pandoc build. The Python fallback exporters write plain text and
    # cannot place an image at all, so rendering diagrams for them would spend a
    # browser launch on files that could not use the result.
    diagrams = (
        prepare_diagrams(
            md_targets,
            formats=export_formats,
            asset_dir=ctx.out_root / "diagrams",
            work_dir=ctx.out_root / "diagram_sources",
        )
        if args.with_pandoc
        else DiagramStage()
    )
    for line in render_diagram_report(diagrams):
        print(f"[build] {line}")

    export_log: Dict[str, str] = {}
    for md in md_targets:
        conv = convert_markdown_exports(
            md,
            prefer_pandoc=args.with_pandoc,
            formats=export_formats,
            pdf_engine=args.pdf_engine,
            sources=diagrams.sources.get(md),
        )
        missing_diagrams = diagrams.formats_missing(md)
        for fmt, result in conv.items():
            export_log[f"{md.name}->{fmt}"] = apply_diagram_route(
                result, fmt, unrendered=fmt in missing_diagrams
            )
        for fmt in export_formats:
            export_path = export_path_for(md, fmt)
            if export_path.exists():
                generated_docs.append(export_path)

    if not args.with_pandoc:
        export_log["pandoc"] = "skip:not-requested (fallback exporters used)"

    export_routes = summarize_export_routes(export_log, pandoc_requested=args.with_pandoc)
    strict_export_failure = bool(export_routes["degraded"]) and args.strict_exports
    for line in render_export_route_report(export_routes, strict=args.strict_exports):
        print(f"[build] {line}")

    toolchain_record, toolchain_drift = describe_export_toolchain(
        resolved_pdf_engine=(export_routes["by_format"].get("pdf") or {}).get("engine"),
        verify=args.with_pandoc,
    )
    if "error" in toolchain_record:
        print(
            "[build] Export toolchain declaration unusable: "
            f"{toolchain_record['error']['message']}"
        )
    for line in render_toolchain_report(toolchain_record):
        print(f"[build] {line}")
    strict_toolchain_failure = bool(toolchain_drift) and args.strict_exports

    print("[build] Building SharePoint package...")
    manifest = build_sharepoint_package(ctx, model, generated_docs)

    summary = {
        "ok": not (strict_export_failure or strict_toolchain_failure),
        "generated_at": model.get("generated_at"),
        "source_commit": get_source_commit(),
        # The toolchain that built it. The governance repository pins it; the
        # two commits together say exactly what produced the outputs.
        "toolchain_commit": get_source_commit(TOOL_ROOT),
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
        # What was drawn, by which renderer, and what it cost. Kept here and never
        # written into the package: the rendered bytes are not reproducible across
        # machines, so a digest that saw them would demand approval for every
        # build. The source digest of each diagram is recorded instead, which is
        # the value the approval gate actually tracks.
        "diagrams": diagrams.to_dict(),
        # Which engine actually rendered each format, so an auditor reading the
        # artifact can tell a branded publish from a downgraded one after the
        # build log has scrolled away.
        "export_routes": {**export_routes, "strict_exports": args.strict_exports},
        # Declared pins beside the versions that actually rendered. Kept here and
        # never written into the package: the package's text is covered by
        # render_sha256, and a digest that moved with the local toolchain would
        # demand approval for builds that published identical words.
        "export_toolchain": {**toolchain_record, "drifted_blocking": toolchain_drift},
        "bundle_hash_sha256": str(manifest.get("bundle_hash_sha256") or ""),
        "sharepoint_manifest": manifest,
        "template_engine": "enabled",
    }

    # Written before the strict-mode exit so the downgrade is on record as
    # evidence rather than only in a failed build's console output.
    write_json(ctx.out_root / "build_summary.v1.json", summary)
    print(json.dumps(summary, indent=2))

    if strict_export_failure:
        # Names the route each format actually took rather than asserting a cause.
        # There is more than one way to degrade now -- a Python fallback exporter, or
        # a perfectly branded document whose diagrams stayed as source -- and a
        # refusal that always blames the exporter sends half the readers of it to the
        # wrong fix. The warning block above carries the remedy for each.
        degraded = ", ".join(
            f"{fmt}={'+'.join(sorted(export_routes['by_format'][fmt]['routes']))}"
            for fmt in export_routes["degraded_formats"]
        )
        print(
            "[build] Refusing to publish: a requested export did not take its "
            f"governed route ({degraded}). Fix the cause named above, or drop "
            "--strict-exports.",
            file=sys.stderr,
        )
        return 3

    if strict_toolchain_failure:
        print(
            "[build] Refusing to publish: the PDF was not rendered by the engine "
            f"this repository pins ({', '.join(toolchain_drift)}). The declaration in "
            "docs/single_source/export_templates/export_toolchain.v1.json is what "
            "governance approved the published appearance against, so publishing "
            "from a different renderer would ship an unreviewed look.",
            file=sys.stderr,
        )
        return 4

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

