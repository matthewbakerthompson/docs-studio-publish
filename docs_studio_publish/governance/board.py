"""The board's view of a governance repository: the index, and the sign-offs.

What terrane-governance's build assembled for its `index` and `signoff`
commands, for this toolchain: the repository read once, every record's
approval digest (its fields and its text resolved with the decision's own
values left as names), the sign-off register read against those digests,
and where each record stands with the board.
"""

from __future__ import annotations

import datetime as dt
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .baseline import Baseline, BaselineError, read_baseline, unsigned, write_baseline
from .config import Config, load_config
from .content import Corpus, read_corpus
from .findings import Finding
from .fingerprints import requirements_digest
from .index import build_index, check_index, counts_line, write_index
from .lifecycle import Status, resolve
from .signoffs import Book, Standing, approval_digest, legacy_digest, on_text, read_book, standing
from .singlesource import Resolver, relation_values


@dataclass
class Board:
    config: Config
    corpus: Corpus
    date: str
    digests: Dict[str, str]
    #: Each record's fingerprint over only what it requires.
    requirements: Dict[str, str]
    signoffs: Book
    standings: Dict[str, Standing]
    statuses: Dict[str, Status]
    commit: str = ""
    #: What the baseline file says; empty where there is none or it did not read.
    baseline: Baseline = field(default_factory=lambda: Baseline(None))
    #: The errors a record has, which a board does not sign off over.
    findings: List[Finding] = field(default_factory=list)
    #: Each record with a `governance-signoff/1` file: its legacy digest, the
    #: one those files bind to (`signoffs.legacy_digest`).
    legacy: Dict[str, str] = field(default_factory=dict)


def source_commit(root: Path) -> str:
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def prepare(root: Path, date: Optional[str] = None, findings: Iterable[Finding] = ()) -> Board:
    config = load_config(Path(root))
    date = date or dt.date.today().isoformat()
    on = dt.date.fromisoformat(date)
    corpus = read_corpus(config)
    relations = relation_values(corpus)
    neutral = Resolver(config, date, relations, neutral=True)
    texts = {r.id: neutral.resolve(r).text for r in corpus.all()}
    # `derive` writes a standard's framework references only from a catalog.
    references = config.path("references")
    catalog = references is not None and references.is_file()
    digests = {r.id: approval_digest(r, texts[r.id], catalog) for r in corpus.all()}
    requirements = {r.id: requirements_digest(r, texts[r.id], config.approval.parts_for(r.kind), catalog)
                    for r in corpus.all()}
    book = read_book(config, digests)
    baseline = read_baseline(config, digests)
    # A format 1 file binds to the digest as it was taken before kinds; it is
    # worked out only for the records that have one.
    older = sorted({s.record for s in book.signoffs if not s.is_v2})
    legacy: Dict[str, str] = {}
    if older:
        before = Resolver(config, date, relations, neutral=True, settings_as_names=False)
        legacy = {rid: legacy_digest(corpus.get(rid), before.resolve(corpus.get(rid)).text) for rid in older}

    def stand(rid, digest):
        entry = baseline.records.get(rid)
        return standing(book, rid, digest, on, entry.sha256 if entry else "",
                        config.approval.needed_kinds(entry.status) if entry else (), legacy=legacy.get(rid, ""),
                        requirements=requirements[rid], baseline_status=entry.status if entry else "")
    return Board(
        config=config, corpus=corpus, date=date, digests=digests, requirements=requirements, signoffs=book,
        standings={rid: stand(rid, digest) for rid, digest in digests.items()},
        statuses={r.id: resolve(r.status, config.lifecycle) for r in corpus.all()},
        commit=source_commit(Path(root)), findings=list(findings), baseline=baseline, legacy=legacy,
    )


def index_report(root: Path, *, check: bool) -> Dict[str, object]:
    """Write the index, or with `check` say whether the committed one is current."""
    corpus = read_corpus(load_config(Path(root)))
    index, problems, notes = build_index(corpus)
    lines = ["error: %s" % p for p in problems] + ["note: %s" % n for n in notes]
    if check:
        ok, line = check_index(corpus, index)
        return {"ok": ok and not problems, "exit_code": 0 if ok and not problems else 1,
                "report": lines + [line]}
    rel = write_index(corpus, index)
    if rel is None:
        return {"ok": False, "exit_code": 2, "report": lines + ["error: governance.yaml names no index path"]}
    return {"ok": not problems, "exit_code": 1 if problems else 0, "report": lines + ["%s: %s" % (rel, counts_line(index))]}


# -- the board's decisions --------------------------------------------------------


def record_errors(root: Path, adopting: str = "") -> List[Finding]:
    """The errors this toolchain's quality gate finds in each record, which a
    board does not sign off over (a missing sign-off aside: that is what the
    decision gives).

    The gate holds a record to the adoption bar only once it is in force. The
    record named by `adopting` is about to be, so what stands between it and
    adoption counts as its errors too: `--adopt` never puts in force what the
    next build refuses."""
    from ..authoring.corpus import load_config as load_build_config, parse_sources
    from ..lifecycle import GovernancePolicy
    from ..quality import entity_adoption_gaps, evaluate_model_quality

    cfg = load_build_config(Path(root))
    model = parse_sources(Path(root), cfg)
    policy = GovernancePolicy.from_mapping(cfg.get("governance"))
    report = evaluate_model_quality(model, policy)
    found = [(f.code, f.entity_id, f.message) for f in report.errors]
    found += [(gap["code"], row["entity_id"], gap["message"]) for row in entity_adoption_gaps(model, policy)
              if row["entity_id"] == adopting for gap in row["reasons"]]
    # One already in force has the same gaps from both.
    return [Finding(code, "error", rid, message) for code, rid, message in dict.fromkeys(found)
            if code not in ("adopted_signoff_missing", "signoff_missing")]


def _check_adoption(state: Board, record_id: str, reference: str) -> None:
    """The sign-offs the rules ask for before the board's own cover the text it
    adopts. Under rules that ask for an adoption review, that is the text its
    submission's reviewer approved: a baseline text whose entry carries the
    adoption review, or one a live adoption_review sign-off on this reference
    covers."""
    from .signoffs import SignoffError

    if record_id not in state.digests:
        return
    needed = state.config.approval.needed_kinds("Adopted")
    if "adoption_review" in needed:
        _check_reviewed_text(state, record_id, reference)
    standing = state.standings[record_id]
    missing = [k for k in needed if k != "board" and k not in standing.kinds and k not in standing.baseline_kinds]
    if missing:
        raise SignoffError("%s cannot be adopted before the sign-offs its rules ask for cover its present text "
                           "(governance.yaml approval.require); missing: %s" % (record_id, ", ".join(missing)))


def _check_reviewed_text(state: Board, record_id: str, reference: str) -> None:
    from .signoffs import SignoffError, _covering

    digest = state.digests[record_id]
    if "adoption_review" in state.standings[record_id].baseline_kinds:
        return
    on = dt.date.fromisoformat(state.date)
    live = [s for s in state.signoffs.of(record_id)
            if dt.date.fromisoformat(s.decided) <= on and not s.revoked]
    reference = reference.strip()
    if any(s.kind == "adoption_review" and str(s.data.get("reference") or "").strip() == reference
           for s in _covering(live, digest, on, state.requirements[record_id],
                              legacy=state.legacy.get(record_id, ""))):
        return
    raise SignoffError("%s's present text is not the text its submission %s was approved on; take the later "
                       "submission to the board" % (record_id, reference))


def _line(s, digest: str, legacy: str = "") -> str:
    from .signoffs import DECISION_WORDS

    if s.revoked:
        state = "revoked %s" % str(s.revoked.get("at") or "")[:10]
    elif on_text(s, digest, legacy):
        state = "this text"
    else:
        state = "an earlier text"
    return "  %s  %-24s %-15s %s  %s, by %s  [%s]" % (s.id, DECISION_WORDS.get(s.decision, s.decision), s.kind,
                                                      s.decided, s.board, ", ".join(s.decided_by), state)


def signoff_report(root: Path, action: str, target: str = "", *, date: Optional[str] = None, decision: str = "approved",
                   board: str = "", by: str = "", decided: str = "", reference: str = "", evidence: str = "",
                   no_chair: bool = False, conditions: str = "", expires: str = "", adopt: bool = False,
                   reason: str = "", at: Optional[str] = None, kind: str = "board",
                   amends: str = "") -> Dict[str, object]:
    """Record, revoke or list a board's decisions, as terrane-governance's
    `signoff` command did, on this toolchain's checks."""
    from .content import read_corpus as reread
    from .signoffs import SignoffError, add_block, adopt as adopt_record, describe, record_signoff

    lines: List[str] = []
    root = Path(root)
    try:
        if action == "record":
            if not target:
                return {"ok": False, "exit_code": 2, "report": ["error: name the record the board decided on"]}
            if adopt and decision not in ("approved", "approved_with_conditions"):
                return {"ok": False, "exit_code": 2, "report": ["error: --adopt goes with an approval, not with %s" % decision]}
            if adopt and kind != "board":
                return {"ok": False, "exit_code": 2, "report": [
                    "error: --adopt goes with a board sign-off, not with %s: only the board adopts a record" % kind]}
            state = prepare(root, date, record_errors(root, adopting=target if adopt else ""))
            if adopt:
                _check_adoption(state, target, reference)
            s = record_signoff(state, target, decision, board, by.split(","), decided, reference, evidence,
                               chair_approved=not no_chair, conditions=conditions.split(";"), expires=expires, at=at,
                               kind=kind, amends=amends)
            lines += ["recorded %s: %s on %s's present text (%s)" % (s.id, s.decision, s.record, s.digest[:12]),
                      "  %s" % state.config.rel(s.path)]
            if adopt:
                record = state.corpus.get(target)
                before = adopt_record(record, s)
                corpus = reread(state.config)
                write_index(corpus, build_index(corpus)[0])
                lines.append("%s's status: Adopted, was %s; the index is rewritten" % (record.id, before or "unstated"))
            after = prepare(root, date)
            lines.append("%s: %s" % (target, describe(after.standings[target])))
            return {"ok": True, "exit_code": 0, "report": lines}
        if action in ("revoke", "met"):
            if not target:
                return {"ok": False, "exit_code": 2, "report": ["error: name the sign-off"]}
            state = prepare(root, date)
            key = "revoked" if action == "revoke" else "conditions_met"
            s = add_block(state.signoffs, target, key, by, reason, at=at)
            after = prepare(root, date)
            return {"ok": True, "exit_code": 0, "report": [
                "%s: %s" % (s.id, "revoked" if key == "revoked" else "its conditions are met"),
                "%s: %s" % (s.record, describe(after.standings[s.record]))]}
        if action == "baseline":
            state = prepare(root, date)
            path = write_baseline(state)
            taken = len(unsigned(state))
            left = len(state.digests) - taken
            return {"ok": True, "exit_code": 0, "report": [
                "wrote %s: %d records" % (state.config.rel(path), taken)
                + ("; %d with sign-offs left out" % left if left else "")]}
        if action == "list":
            state = prepare(root, date)
            if target and state.corpus.get(target) is None:
                return {"ok": False, "exit_code": 2, "report": ["error: no record %s" % target]}
            quiet = exempt = bare = 0
            for rid in ([target] if target else sorted(state.digests)):
                st = state.standings[rid]
                if st.state in ("none", "baseline") and not target:
                    if st.state == "none":
                        quiet += 1
                    elif st.baseline_kinds:
                        exempt += 1
                    else:
                        bare += 1
                    continue
                lines.append("%s  %s  %s" % (rid, state.statuses[rid].governed, describe(st)))
                lines += [_line(s, state.digests[rid], state.legacy.get(rid, "")) for s in state.signoffs.of(rid)]
            if quiet:
                lines.append("%d other record%s with no sign-off" % (quiet, "" if quiet == 1 else "s"))
            if exempt:
                lines.append("%d other record%s approved before this register, covered by the baseline until "
                             "the text changes" % (exempt, "" if exempt == 1 else "s"))
            if bare:
                lines.append("%d other record%s in the baseline covering no sign-off (baselined at a status that "
                             "needed none)" % (bare, "" if bare == 1 else "s"))
            problems = ["error: %s" % message for _, message in state.signoffs.problems]
            problems += ["error: %s" % message for message in state.baseline.problems]
            return {"ok": not problems, "exit_code": 1 if problems else 0, "report": lines + problems}
    except (SignoffError, BaselineError) as exc:
        return {"ok": False, "exit_code": 1, "report": lines + ["error: %s" % exc]}
    return {"ok": False, "exit_code": 2, "report": ["error: no action %r" % action]}
