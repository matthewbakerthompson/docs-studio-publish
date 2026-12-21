"""A board's sign-off on a document, bound to the text it approved.

The method's ARB scripts brought across: recording a decision (its upsert
and approve), revoking one, listing them, validating the store, and the
promotion gate that would not publish an approved document without a
sign-off on exactly what was published. Two things change on the way.

The method kept every sign-off in one store and bound each to the whole
build's bundle hash, so a typo fixed in one standard orphaned the approval of
every policy, and two approvals recorded on two branches conflicted in one
file. Here each sign-off is a file of its own under `register/signoffs/`,
committed, and binds to its record's approval digest: the record's fields and
resolved text, every chunk it places included, less what the decision itself
moves (its status, its approval fields, its review dates) and the build's
date. A chunk reworded under an approved policy makes the policy's approval
stale; adopting the policy on the board's word does not.

A sign-off is not edited. A revocation, or the board's conditions being met,
is a block added to its file once; git keeps who changed what and when.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .approval_rules import KINDS
from .content import ID_PATTERN, Corpus, Record, snake
from .findings import Finding
from .fingerprint import canonical, sha256
from .lifecycle import ADOPTED, Status
from .register import RegisterError, _no_duplicates, utc_now

FORMAT = "governance-signoff/2"
FORMAT_V1 = "governance-signoff/1"
DECISIONS = ("approved", "approved_with_conditions", "rejected", "deferred")
APPROVING = ("approved", "approved_with_conditions")
DECISION_WORDS = {"approved": "Approved", "approved_with_conditions": "Approved with conditions",
                  "rejected": "Rejected", "deferred": "Deferred"}
#: The fields a decision moves, left out of what it binds to: a record
#: adopted on the board's word would otherwise stop matching the sign-off
#: that adopted it, and the approval record a sign-off fills would void it.
LIFECYCLE = frozenset({
    "status", "approval_status", "approval_date", "approved_by", "approval_reference", "approval_evidence_link",
    "approval_board", "approval_conditions", "effective_date", "next_review_date", "last_reviewed",
    "last_review_date"})
#: What a sign-off's file holds; `conditions`, `expires`, `commit`, `title`
#: and the two added blocks are optional. Format 2 adds `kind` and
#: `requirements_sha256`, and `amends` exactly when the kind is `minor`.
REQUIRED = ("format", "id", "record", "version", "approval_sha256", "decision", "board", "decided_by",
            "chair_approved", "decided", "reference", "evidence", "recorded_at")
REQUIRED_V2 = ("kind", "requirements_sha256")
ID_RE = re.compile(r"^%s-\d{4}-\d{2}-\d{2}-[0-9a-f]{6}$" % ID_PATTERN)
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: `**Status**: Draft` and `- **Status**: Draft`, the way a document's
#: header and a pattern's metadata list give a field.
FIELD_LINE = re.compile(r"^([ \t]*(?:[-*][ \t]+)?\*\*([^*\r\n]+)\*\*:[ \t]*)([^\r\n]*?)([ \t]*)(\r?)$", re.M)
#: `| Approval Status | Draft |`, a field in a document's control table.
FIELD_ROW = re.compile(r"^([ \t]*\|[ \t]*([^|\r\n]+?)[ \t]*\|[ \t]*)([^|\r\n]*?)([ \t]*\|[ \t]*)(\r?)$", re.M)


class SignoffError(ValueError):
    pass


# ---------------------------------------------------------------- the digest

def approval_text(text: str) -> str:
    """A record's resolved text with the lines a decision moves masked."""
    def mask(m: re.Match) -> str:
        key = snake(m.group(2))
        if key not in LIFECYCLE:
            return m.group(0)
        return "%s<%s>%s%s" % (m.group(1), key, m.group(4), m.group(5))

    return FIELD_ROW.sub(mask, FIELD_LINE.sub(mask, text))


def _plain(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def approval_digest(record: Record, neutral_text: str, catalog: bool = False) -> str:
    """What a sign-off binds to. `neutral_text` is the record resolved with
    its decision's variables and the date left as names (`Resolver(...,
    neutral=True)`). `catalog` says whether the repository keeps a reference
    catalog, from which `derive` writes a standard's framework references."""
    from ..derive import mask_derived
    fields = {k: v for k, v in record.meta.items() if k not in LIFECYCLE}
    text = approval_text(mask_derived(record.kind, neutral_text.replace("\r\n", "\n"), catalog=catalog,
                                      meta=record.meta))
    return sha256(canonical({"id": record.id, "fields": _plain(fields), "text": text}))


def legacy_digest(record: Record, neutral_text: str) -> str:
    """What a `governance-signoff/1` file binds to: the digest as it was
    taken before sign-off kinds, with nothing masked as derived and the
    organization's settings at their values (`Resolver(..., neutral=True,
    settings_as_names=False)`). An approval in that format stands on it
    until the text changes, as it always did."""
    fields = {k: v for k, v in record.meta.items() if k not in LIFECYCLE}
    return sha256(canonical({"id": record.id, "fields": _plain(fields), "text": approval_text(neutral_text)}))


def on_text(s: "Signoff", digest: str, legacy: str = "") -> bool:
    """Whether a sign-off is on a text: a format 2 file by the text's
    fingerprint, a format 1 file by its legacy digest, never the other way."""
    return bool(s.digest) and s.digest == (digest if s.is_v2 else legacy)


# ---------------------------------------------------------------- the records

@dataclass
class Signoff:
    path: Path
    data: dict

    @property
    def id(self) -> str:
        return str(self.data.get("id") or "")

    @property
    def record(self) -> str:
        return str(self.data.get("record") or "")

    @property
    def digest(self) -> str:
        return str(self.data.get("approval_sha256") or "")

    @property
    def is_v2(self) -> bool:
        return self.data.get("format") == FORMAT

    @property
    def kind(self) -> str:
        return str(self.data.get("kind") or "board") if self.is_v2 else "board"

    @property
    def requirements_digest(self) -> str:
        return str(self.data.get("requirements_sha256") or "") if self.is_v2 else ""

    @property
    def amends(self) -> str:
        return str(self.data.get("amends") or "") if self.is_v2 else ""

    @property
    def decision(self) -> str:
        return str(self.data.get("decision") or "")

    @property
    def decided(self) -> str:
        return str(self.data.get("decided") or "")

    @property
    def board(self) -> str:
        return str(self.data.get("board") or "")

    @property
    def decided_by(self) -> List[str]:
        return [str(x) for x in self.data.get("decided_by") or []]

    @property
    def conditions(self) -> List[str]:
        return [str(x) for x in self.data.get("conditions") or [] if str(x).strip()]

    @property
    def expires(self) -> str:
        return str(self.data.get("expires") or "")

    @property
    def revoked(self) -> Optional[dict]:
        return self.data.get("revoked") or None

    @property
    def conditions_met(self) -> Optional[dict]:
        return self.data.get("conditions_met") or None

    def order(self) -> Tuple[str, str]:
        return self.decided, str(self.data.get("recorded_at") or "")

    def issues(self, on: dt.date) -> List[str]:
        """Why an approving sign-off does not approve yet, as the method's
        promotion gate asked: the chair, the expiry, the conditions."""
        out = []
        if self.data.get("chair_approved") is not True:
            out.append("the chair has not approved it")
        if self.expires and dt.date.fromisoformat(self.expires) < on:
            out.append("it expired on %s" % self.expires)
        if self.decision == "approved_with_conditions" and self.conditions and not self.conditions_met:
            out.append("its conditions are not met yet (%s)" % "; ".join(self.conditions))
        return out

    def values(self) -> Dict[str, str]:
        """The approval record's variables, as the decision fills them."""
        return {"approval_status": DECISION_WORDS.get(self.decision, self.decision),
                "approval_date": self.decided, "approved_by": ", ".join(self.decided_by),
                "approval_reference": str(self.data.get("reference") or ""),
                "approval_evidence_link": str(self.data.get("evidence") or ""),
                "approval_board": self.board,
                "approval_conditions": "; ".join(self.conditions) or "None"}


def _problems(data: dict, path: Path, known: Set[str]) -> List[str]:
    if not isinstance(data, dict):
        return ["it is not a JSON object"]
    out = ["it has no %s" % key for key in REQUIRED if key not in data]
    fmt = data.get("format", FORMAT)
    if fmt not in (FORMAT, FORMAT_V1):
        out.append("its format is %r, not %s" % (data.get("format"), FORMAT))
    if fmt == FORMAT_V1:
        out += ["a %s file has no %s" % (FORMAT_V1, key) for key in REQUIRED_V2 + ("amends",) if key in data]
    if fmt == FORMAT:
        out += ["it has no %s" % key for key in REQUIRED_V2 if key not in data]
        if "kind" in data and data.get("kind") not in KINDS:
            out.append("its kind %r is not one of %s" % (data.get("kind"), ", ".join(KINDS)))
        if "requirements_sha256" in data and not HASH_RE.match(str(data.get("requirements_sha256") or "")):
            out.append("its requirements_sha256 is not a SHA-256")
        if data.get("kind") == "minor" and "amends" not in data:
            out.append("it has no amends")
        if "amends" in data:
            if data.get("kind") != "minor":
                out.append("only a minor sign-off amends a text")
            elif not HASH_RE.match(str(data.get("amends") or "")):
                out.append("its amends is not a SHA-256")
    sid = str(data.get("id") or "")
    if sid and sid != path.stem:
        out.append("it says its id is %s, and its file is %s" % (sid, path.name))
    if sid and not ID_RE.match(sid):
        out.append("its id %r is not a sign-off id (POL-001-2026-03-15-1a2b3c)" % sid)
    rid = str(data.get("record") or "")
    if rid and rid not in known:
        out.append("it signs off %s, which is not a record" % rid)
    if "decision" in data and data.get("decision") not in DECISIONS:
        out.append("its decision %r is not one of %s" % (data.get("decision"), ", ".join(DECISIONS)))
    if "approval_sha256" in data and not HASH_RE.match(str(data.get("approval_sha256") or "")):
        out.append("its approval_sha256 is not a SHA-256")
    by = data.get("decided_by")
    if "decided_by" in data and (not isinstance(by, list) or not [x for x in by if str(x).strip()]):
        out.append("decided_by names no one")
    if "chair_approved" in data and not isinstance(data.get("chair_approved"), bool):
        out.append("chair_approved is true or false")
    for key in ("decided", "expires"):
        value = str(data.get(key) or "")
        if value and not _is_date(value):
            out.append("its %s %r is not a date (YYYY-MM-DD)" % (key, value))
    for key in ("board", "reference", "evidence"):
        if key in data and not str(data.get(key) or "").strip():
            out.append("its %s is empty" % key)
    for key in ("revoked", "conditions_met"):
        block = data.get(key)
        if block in (None, ""):
            continue
        if not isinstance(block, dict) or not all(str(block.get(k) or "").strip() for k in ("at", "by", "reason")):
            out.append("its %s block needs at, by and reason" % key)
    return out


def _is_date(text: str) -> bool:
    if not DATE_RE.match(text):
        return False
    try:
        dt.date.fromisoformat(text)
        return True
    except ValueError:
        return False


@dataclass
class Book:
    """Every sign-off in the repository, and what did not read."""
    folder: Optional[Path]
    signoffs: List[Signoff] = field(default_factory=list)
    #: (record or "", what is wrong), each naming the file.
    problems: List[Tuple[str, str]] = field(default_factory=list)

    def get(self, signoff_id: str) -> Optional[Signoff]:
        for s in self.signoffs:
            if s.id == signoff_id:
                return s
        return None

    def of(self, record_id: str) -> List[Signoff]:
        return sorted((s for s in self.signoffs if s.record == record_id), key=Signoff.order)


def read_book(config, known: Iterable[str]) -> Book:
    folder = config.path("signoffs")
    book = Book(folder)
    if folder is None or not folder.is_dir():
        return book
    known = set(known)
    for path in sorted(folder.glob("*.json")):
        rel = config.rel(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
        except (ValueError, RegisterError) as exc:
            book.problems.append(("", "%s does not read: %s" % (rel, exc)))
            continue
        problems = _problems(data, path, known)
        if problems:
            rid = str(data.get("record") or "") if isinstance(data, dict) else ""
            book.problems.append((rid if rid in known else "", "%s: %s" % (rel, "; ".join(problems))))
            continue
        book.signoffs.append(Signoff(path, data))
    return book


# ---------------------------------------------------------------- where a record stands

@dataclass
class Standing:
    record: str
    #: approved: a sign-off approves this text. incomplete: one would, but
    #: for its chair, expiry or conditions. decided: the board's last word on
    #: this text was rejected or deferred. stale: an approval of an earlier
    #: text. revoked: the approval of this text was withdrawn.
    #: baseline: approved before this register, and unchanged since. none.
    state: str
    signoff: Optional[Signoff] = None
    issues: List[str] = field(default_factory=list)
    #: For each kind, the latest approving sign-off without issues that
    #: covers the present text, directly or carried over a minor sign-off.
    kinds: Dict[str, Signoff] = field(default_factory=dict)
    #: The present text is the baseline's.
    baseline: bool = False
    #: The kinds the baseline covers: those the rules require at the entry's
    #: status, less any a later decision on this text turned down.
    baseline_kinds: Tuple[str, ...] = ()
    #: The governed status the baseline entry recorded, where there is one.
    baseline_status: str = ""

    @property
    def approved(self) -> bool:
        return self.state == "approved"


def _covering(live: List[Signoff], digest: str, on: dt.date, requirements: str = "", seen: frozenset = frozenset(),
              blocked: frozenset = frozenset(), legacy: str = "") -> List[Signoff]:
    """The approving sign-offs covering a text: those on it, and those on the
    text a minor sign-off on it amends, when that text has a format 2
    approval over the same requirements. `requirements` is the present
    text's requirements fingerprint: every link of a chain must keep it, so
    a minor carries only where its own and its anchor's equal it, and
    nothing is carried without it. `seen` ends a cycle. `blocked` is the
    kinds a newer text turned down (or has approved only incompletely),
    which an older text's approval cannot bring back. `legacy` is the
    present text's legacy digest, which a format 1 file is matched against;
    an older text has none, so a format 1 file is never carried."""
    # Per kind, the latest decision on the text decides: a later rejection or
    # deferral of a kind takes that kind's approval away.
    latest: Dict[str, Signoff] = {}
    for s in sorted((s for s in live if on_text(s, digest, legacy)), key=Signoff.order):
        latest[s.kind] = s
    direct = [s for s in latest.values() if s.decision in APPROVING and not s.issues(on)]
    out = [s for s in direct if s.kind not in blocked]
    blocked = blocked | {k for k in latest if k not in {s.kind for s in direct}}
    for m in out[:]:
        if m.kind != "minor" or not m.amends or m.amends == digest or m.amends in seen:
            continue
        if not requirements or m.requirements_digest != requirements:
            continue
        anchored = any(on_text(s, m.amends) and s.decision in APPROVING and not s.issues(on)
                       and s.requirements_digest == requirements for s in live)
        if anchored:
            out += _covering(live, m.amends, on, requirements, seen | {digest}, blocked)
    return out


def standing(book: Book, record_id: str, digest: str, on: dt.date, baseline_digest: str = "",
             baseline_kinds: Iterable[str] = (), legacy: str = "", requirements: str = "",
             baseline_status: str = "") -> Standing:
    """Where a record stands with the board on a date: a sign-off decided
    after the date was not there yet, so a build of a past date reads the
    approvals of that date. `legacy` is the present text's legacy digest,
    for the record's `governance-signoff/1` files; `requirements` its
    requirements fingerprint, which a minor sign-off must keep to carry
    anything over; `baseline_status` the status its baseline entry records."""
    st = _standing(book, record_id, digest, on, baseline_digest, baseline_kinds, legacy, requirements)
    if st.baseline:
        st.baseline_status = baseline_status
    return st


def _standing(book: Book, record_id: str, digest: str, on: dt.date, baseline_digest: str,
              baseline_kinds: Iterable[str], legacy: str, requirements: str) -> Standing:
    mine = [s for s in book.of(record_id) if dt.date.fromisoformat(s.decided) <= on]
    live = [s for s in mine if not s.revoked]
    kinds: Dict[str, Signoff] = {}
    for s in sorted(_covering(live, digest, on, requirements, legacy=legacy), key=Signoff.order):
        kinds[s.kind] = s
    baseline = bool(baseline_digest) and baseline_digest == digest
    here = [s for s in live if on_text(s, digest, legacy)]
    withdrawn = [s for s in mine if s.revoked and on_text(s, digest, legacy)]
    # Per kind, the latest decision on this text decides what the baseline
    # still covers: a rejection or a deferral turns the kind down, and so does
    # an approval the board revoked. A revoked rejection is withdrawn, and
    # decides nothing.
    latest: Dict[str, Signoff] = {}
    for s in mine:
        if on_text(s, digest, legacy) and (not s.revoked or s.decision in APPROVING):
            latest[s.kind] = s
    covered = tuple(k for k in baseline_kinds if latest.get(k) is None
                    or (latest[k].decision in APPROVING and not latest[k].revoked)) if baseline else ()
    if here:
        last = here[-1]
        if last.decision in APPROVING:
            issues = last.issues(on)
            return Standing(record_id, "incomplete" if issues else "approved", last, issues, kinds, baseline, covered)
        return Standing(record_id, "decided", last, kinds=kinds, baseline=baseline, baseline_kinds=covered)
    if baseline and (covered or not withdrawn):
        return Standing(record_id, "baseline", baseline=True, baseline_kinds=covered)
    if baseline:    # the baseline text's approval was withdrawn, and nothing else covers it
        return Standing(record_id, "revoked", withdrawn[-1], baseline=True)
    older = [s for s in live if s.decision in APPROVING]
    if older:
        return Standing(record_id, "stale", older[-1])
    if withdrawn:
        return Standing(record_id, "revoked", withdrawn[-1], baseline=baseline, baseline_kinds=covered)
    return Standing(record_id, "none")


def describe(st: Standing) -> str:
    """A record's standing in words, for `signoff list` and the site."""
    s = st.signoff
    if st.state == "baseline":
        label = "baselined as %s" % st.baseline_status if st.baseline_status else "baselined"
        if not st.baseline_kinds:
            return "%s; covers no sign-off" % label
        return "%s: covers %s until its text changes" % (label, ", ".join(st.baseline_kinds))
    if s is None:
        return "no sign-off"
    said = "%s %s (%s)" % (DECISION_WORDS.get(s.decision, s.decision).lower(), s.decided, s.board)
    others = [k for k in st.kinds if k != "board"]
    return {"approved": "approved: %s" % said + ("; kinds: %s" % ", ".join(sorted(st.kinds)) if others else ""),
            "incomplete": "approved, not yet in force: %s" % "; ".join(st.issues),
            "decided": "%s, on this text" % said,
            "stale": "changed since it was %s" % said,
            "revoked": "approval revoked: %s" % str((s.revoked or {}).get("reason") or "")}.get(st.state, st.state)


def findings(corpus: Corpus, statuses: Dict[str, Status], book: Book, standings: Dict[str, Standing],
             required: Set[str]) -> List[Finding]:
    out = [Finding("signoff.invalid", "error", rid, message) for rid, message in book.problems]
    unsigned = 0
    for record in corpus.all():
        st, status = standings[record.id], statuses[record.id]
        needs = status.governed in required
        severity = "error" if needs else "warning"
        s = st.signoff
        if st.state == "incomplete":
            out.append(Finding("signoff.incomplete", severity, record.id,
                               "the board's approval of %s (%s) is not in force: %s" % (
                                   s.decided, s.id, "; ".join(st.issues))))
        elif st.state == "stale":
            out.append(Finding("signoff.stale", severity, record.id,
                               "has changed since the board approved it on %s (%s): its text, its fields or a "
                               "chunk it places; record a sign-off on this text, or put it back" % (s.decided, s.id)))
        elif st.state == "decided" and status.adopted:
            out.append(Finding("signoff.declined", severity, record.id,
                               "says it is Adopted, and the board's last decision on this text was %s (%s, %s)" % (
                                   DECISION_WORDS[s.decision].lower(), s.decided, s.id)))
        elif needs and st.state in ("none", "revoked", "decided"):
            out.append(Finding("signoff.missing", "error", record.id,
                               "is %s, and %s records here need a board sign-off on their present text; %s" % (
                                   status.governed, status.governed,
                                   "its approval was revoked (%s)" % s.id if st.state == "revoked"
                                   else "none is recorded")))
        # Counted once: a record the lines above named is not counted again.
        if status.adopted and not needs and st.state in ("none", "revoked"):
            unsigned += 1
    if unsigned:
        out.append(Finding("signoff.none", "note", "",
                           "%d Adopted record%s carr%s no board sign-off on %s present text; `approval: require: "
                           "Adopted` in governance.yaml would hold them to one" % (
                               unsigned, "" if unsigned == 1 else "s", "ies" if unsigned == 1 else "y",
                               "its" if unsigned == 1 else "their")))
    return out


# ---------------------------------------------------------------- writing

def _write_new(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def record_signoff(build, record_id: str, decision: str, board: str, decided_by: List[str], decided: str,
                   reference: str, evidence: str, chair_approved: bool = True, conditions: Iterable[str] = (),
                   expires: str = "", at: Optional[str] = None, kind: str = "board",
                   amends: str = "") -> Signoff:
    """A decision on a record's present text, written as a new file."""
    record = build.corpus.get(record_id)
    if record is None:
        raise SignoffError("no record %s" % record_id)
    if decision not in DECISIONS:
        raise SignoffError("no decision %r; the decisions are %s" % (decision, ", ".join(DECISIONS)))
    if kind not in KINDS:
        raise SignoffError("no kind %r; the kinds are %s" % (kind, ", ".join(KINDS)))
    if kind == "minor" and not amends:
        raise SignoffError("a minor sign-off names the text it amends (--amends <approval_sha256>)")
    if amends and kind != "minor":
        raise SignoffError("only a minor sign-off amends a text")
    for key, value in (("decided", decided), ("expires", expires)):
        if value and not _is_date(value):
            raise SignoffError("%s %r is not a date (YYYY-MM-DD)" % (key, value))
    decided_by = [x.strip() for x in decided_by if x.strip()]
    missing = [k for k, v in (("board", board), ("decided by", decided_by), ("reference", reference),
                              ("evidence", evidence)) if not v or not str(v).strip()]
    if missing:
        raise SignoffError("a sign-off names its %s" % ", ".join(missing))
    errors = [f for f in build.findings if f.record == record_id and f.severity == "error"
              and not f.code.startswith("signoff.")]
    if errors:
        raise SignoffError("%s has %d error%s, and a board signs off a document that checks:\n  %s" % (
            record_id, len(errors), "" if len(errors) == 1 else "s", "\n  ".join(f.message for f in errors)))
    folder = build.config.path("signoffs")
    if folder is None:
        raise SignoffError("governance.yaml names no signoffs folder")
    digest = build.digests[record_id]
    requirements = build.requirements[record_id]
    if kind == "minor":
        approved = [s for s in build.signoffs.of(record_id) if s.digest == amends and s.decision in APPROVING
                    and not s.revoked and s.is_v2 and s.requirements_digest]
        if not approved:
            raise SignoffError("%s has no approval of the text %s to amend" % (record_id, amends[:12]))
        if approved[-1].requirements_digest != requirements:
            raise SignoffError("what %s requires has changed since the text it amends; this change takes the "
                               "full route" % record_id)
    for s in build.signoffs.of(record_id):
        if (on_text(s, digest, build.legacy.get(record_id, "")) and s.decision == decision
                and s.decided == decided and s.kind == kind and not s.revoked):
            raise SignoffError("this decision on this text is recorded already: %s" % s.id)
    sid = "%s-%s-%s" % (record_id, decided, sha256(canonical([digest, decision, board, decided, kind]))[:6])
    data = {"format": FORMAT, "id": sid, "record": record_id, "title": record.title, "version": record.version,
            "approval_sha256": digest, "requirements_sha256": requirements, "kind": kind, "decision": decision, "board": board.strip(), "decided_by": decided_by,
            "chair_approved": bool(chair_approved), "decided": decided,
            "conditions": [c.strip() for c in conditions if c.strip()], "expires": expires,
            "reference": reference.strip(), "evidence": evidence.strip(), "commit": build.commit,
            "recorded_at": at or utc_now()}
    if kind == "minor":
        data["amends"] = amends
    path = folder / (sid + ".json")
    try:
        _write_new(path, data)
    except FileExistsError:
        raise SignoffError("%s is recorded already" % sid) from None
    return Signoff(path, data)


def add_block(book: Book, signoff_id: str, key: str, by: str, reason: str, at: Optional[str] = None) -> Signoff:
    """A revocation, or the conditions met: added once, never changed."""
    s = book.get(signoff_id)
    if s is None:
        raise SignoffError("no sign-off %s" % signoff_id)
    if s.data.get(key):
        raise SignoffError("%s is %s already (%s)" % (signoff_id, key.replace("_", " "), s.data[key].get("at")))
    if key == "conditions_met" and not s.conditions:
        raise SignoffError("%s set no conditions" % signoff_id)
    if not by.strip() or not reason.strip():
        raise SignoffError("say who, and why")
    data = dict(s.data)
    data[key] = {"at": at or utc_now(), "by": by.strip(), "reason": reason.strip()}
    s.path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return Signoff(s.path, data)


def set_field(record: Record, key: str, value: str) -> Optional[str]:
    """One of the record's own field lines set to `value`, every other byte
    kept: the frontmatter's `key:`, else the first `**Field**:` line whose
    label reads as `key`. What it said before, or None where the record
    has no such line (none is added). A byte-order mark is one of the bytes
    kept."""
    raw = record.source.read_bytes().decode("utf-8")
    front = re.match(r"\A\ufeff?---\r?\n.*?\r?\n---[ \t]*\r?\n", raw, re.S)
    if front:
        line = re.compile(r"^(%s:[ \t]*)([\"']?)([^\r\n]*?)\2([ \t]*\r?)$" % re.escape(key), re.M)
        m = line.search(front.group(0))
        if m:
            start, end = m.span(3)
            record.source.write_bytes((raw[:start] + value + raw[end:]).encode("utf-8"))
            return m.group(3)
    for m in FIELD_LINE.finditer(raw):
        if snake(m.group(2)) == key:
            start, end = m.span(3)
            record.source.write_bytes((raw[:start] + value + raw[end:]).encode("utf-8"))
            return m.group(3)
    return None


def adopt(record: Record, signoff: Signoff) -> str:
    """The record set to Adopted on the board's word, and its typed
    approval status, where it has one, to the decision's: a policy whose
    header still said `Approval Status: Draft` above an approval record
    saying Approved contradicted itself. The status it said before."""
    before = set_field(record, "status", ADOPTED)
    if before is None:
        raise SignoffError("%s states no status to change: give it a status line, or set it by hand" % record.id)
    set_field(record, "approval_status", DECISION_WORDS[signoff.decision])
    return before
