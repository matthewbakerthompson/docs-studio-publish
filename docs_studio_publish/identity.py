r"""Deciding whether two recorded identities are the same person.

Segregation of duties is a comparison between two strings that arrived from two
different systems. Azure DevOps puts a display name in `Build.RequestedFor`.
Microsoft Teams reports an approver as an email address. Microsoft Graph reports
an object ID. A `==` between any two of those is not a control -- it is a
coin toss that reads as a control, which is worse than no control at all.

So comparison here is deliberately three-valued:

    same        the two strings denote one principal
    different   the two strings denote two principals
    unresolved  nothing available locally can decide

`unresolved` exists because the alternative is lying. An object ID and a display
name cannot be reconciled without a directory lookup, and reporting that pair as
`different` would let an author approve their own change by writing their name in
one field and their object ID in the other. Callers enforcing a control must
treat `unresolved` as a rejection; see `docs_studio_publish/approval.py`.

Every match also carries a *basis* -- what actually justified the verdict. That
lets a caller be asymmetric on purpose, which the approval gate is:

  * Rejecting a self-approval accepts any basis, including the weak heuristics.
    Over-matching there only rejects more approvals, which is the safe direction.
  * Authorizing a group member accepts only a strong basis. Over-matching there
    would authorize somebody who is not in the group, which is the unsafe
    direction, so a heuristic match is never enough to authorize.

## What this can detect

  * Case differences in any form. `Matt.Thompson@cardworks.com` and
    `matt.thompson@cardworks.com` are one principal.
  * Surrounding noise: quotes, `mailto:`/`smtp:` prefixes, and the
    `Display Name <address>` form.
  * Object IDs written with or without braces, in any case.
  * Down-level `DOMAIN\user` against the same domain and account.
  * Display names in either order across a comma: `Thompson, Matt` is
    `Matt Thompson`.
  * Separator differences inside a name-like token: `dev.user`, `dev_user`, and
    `dev user` are one key.
  * The common UPN-to-display-name case, as a *weak* basis: the local part
    `matt.thompson` tokenizes to the same name as `Matt Thompson`.

## What this cannot detect, and callers must not assume it does

  * **Two accounts for one human.** `matt.thompson@cardworks.com` and
    `mthompson@cardworks.onmicrosoft.com` are reported `different`. Nothing local
    can join them. Only a directory lookup that maps both to one object ID
    closes this, and it is the largest residual hole in the control.
  * **A display name against an unrelated-looking UPN.** `Matt Thompson` against
    `mthompson@cardworks.com` is `unresolved`, not `same`. The remedy is not a
    better heuristic; it is for both fields to carry the same identity form.
  * **An object ID against anything else.** Always `unresolved`.
  * **A down-level name against a UPN whose local part differs.** sAMAccountName
    and UPN prefix are independently assignable, so `CARDWORKS\mt1` against
    `matt.thompson@cardworks.com` is `unresolved`.
  * **Diacritic variants.** `Jose Garcia` against `José García` is `different`,
    because treating accented and unaccented letters as equal would also merge
    genuinely distinct names in several locales.
  * **Plus-addressing.** `a+ea@x.com` and `a@x.com` are `different`. Entra UPNs
    do not use subaddressing, and stripping the tag would merge two real UPNs.
  * **Aliases and proxy addresses.** A secondary SMTP address is a different key
    from the UPN.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Tuple

FORM_OBJECT_ID = "object_id"
FORM_UPN = "upn"
FORM_DOWN_LEVEL = "down_level"
FORM_DISPLAY_NAME = "display_name"
FORM_ABSENT = "absent"

MATCH_SAME = "same"
MATCH_DIFFERENT = "different"
MATCH_UNRESOLVED = "unresolved"

BASIS_NONE = ""
BASIS_OBJECT_ID = "object_id"
BASIS_UPN = "upn"
BASIS_DOWN_LEVEL = "down_level"
BASIS_DISPLAY_NAME = "display_name"
BASIS_UPN_DISPLAY_HEURISTIC = "upn_display_heuristic"
BASIS_DOWN_LEVEL_HEURISTIC = "down_level_heuristic"

# A basis strong enough to *grant* something. The two heuristics are absent on
# purpose: they are good enough to refuse an approval and not good enough to
# authorize one.
STRONG_BASES = frozenset(
    {BASIS_OBJECT_ID, BASIS_UPN, BASIS_DOWN_LEVEL, BASIS_DISPLAY_NAME}
)

_OBJECT_ID = re.compile(
    r"^\{?([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\}?$"
)
_ANGLE_ADDRESS = re.compile(r"^(?P<display>[^<>]*)<(?P<address>[^<>]+)>$")
_NAME_SEPARATORS = re.compile(r"[\s._\-]+")

_FORM_BASIS = {
    FORM_OBJECT_ID: BASIS_OBJECT_ID,
    FORM_UPN: BASIS_UPN,
    FORM_DOWN_LEVEL: BASIS_DOWN_LEVEL,
    FORM_DISPLAY_NAME: BASIS_DISPLAY_NAME,
}


@dataclass(frozen=True)
class Identity:
    """One recorded identity, classified and reduced to a comparison key."""

    raw: str
    form: str
    key: str
    local: str = ""
    domain: str = ""
    display_hint: str = ""

    @property
    def present(self) -> bool:
        return self.form != FORM_ABSENT and bool(self.key)

    def to_dict(self) -> dict[str, str]:
        """Safe to put in evidence: this is metadata already recorded there."""
        return {"form": self.form, "key": self.key}


@dataclass(frozen=True)
class IdentityMatch:
    verdict: str
    basis: str
    left: Identity
    right: Identity

    @property
    def decided(self) -> bool:
        return self.verdict != MATCH_UNRESOLVED

    @property
    def strong(self) -> bool:
        return self.verdict == MATCH_SAME and self.basis in STRONG_BASES

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "basis": self.basis,
            "left_form": self.left.form,
            "right_form": self.right.form,
        }


def name_key(text: Any) -> str:
    """Reduce a name-like string to ordered, separator-insensitive tokens.

    `Thompson, Matt` becomes `matt thompson` so the two conventional orderings
    agree. The reversal is applied only to a single comma, because a name with
    two commas is not a `Last, First` pair and guessing at it would invent
    matches.
    """
    if not isinstance(text, str):
        return ""
    cleaned = unicodedata.normalize("NFKC", text).strip()
    if cleaned.count(",") == 1:
        last, _, first = cleaned.partition(",")
        if last.strip() and first.strip():
            cleaned = f"{first.strip()} {last.strip()}"
    tokens = []
    for token in _NAME_SEPARATORS.split(cleaned):
        alphanumeric = "".join(character for character in token if character.isalnum())
        if alphanumeric:
            tokens.append(alphanumeric.casefold())
    return " ".join(tokens)


def normalize_group_name(value: Any) -> str:
    """Group names are compared as text, since a group is not a principal here."""
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def normalize_identity(value: Any) -> Identity:
    """Classify one recorded identity. Anything unusable becomes `absent`.

    `absent` rather than an exception, because the caller enforcing a control
    needs to reject and say why, not crash the pipeline step that was about to
    record the rejection.
    """
    if not isinstance(value, str):
        return Identity(raw="", form=FORM_ABSENT, key="")

    raw = value.strip()
    text = unicodedata.normalize("NFKC", raw).strip().strip("\"'").strip()
    if not text:
        return Identity(raw=raw, form=FORM_ABSENT, key="")

    display_hint = ""
    angle = _ANGLE_ADDRESS.match(text)
    if angle:
        display_hint = angle.group("display").strip().strip("\"'").strip()
        text = angle.group("address").strip()

    lowered = text.casefold()
    for prefix in ("mailto:", "smtp:"):
        if lowered.startswith(prefix):
            text = text[len(prefix) :].strip()
            break

    object_id = _OBJECT_ID.match(text)
    if object_id:
        return Identity(
            raw=raw,
            form=FORM_OBJECT_ID,
            key=object_id.group(1).casefold(),
            display_hint=display_hint,
        )

    if text.count("\\") == 1:
        domain, _, local = text.partition("\\")
        if domain.strip() and local.strip():
            return Identity(
                raw=raw,
                form=FORM_DOWN_LEVEL,
                key=f"{domain.strip().casefold()}\\{local.strip().casefold()}",
                local=local.strip(),
                domain=domain.strip(),
                display_hint=display_hint,
            )

    if text.count("@") == 1 and not any(character.isspace() for character in text):
        local, _, domain = text.partition("@")
        if local and domain:
            return Identity(
                raw=raw,
                form=FORM_UPN,
                key=f"{local.casefold()}@{domain.casefold()}",
                local=local,
                domain=domain,
                display_hint=display_hint,
            )

    key = name_key(text)
    if not key:
        return Identity(raw=raw, form=FORM_ABSENT, key="")
    return Identity(
        raw=raw,
        form=FORM_DISPLAY_NAME,
        key=key,
        local=text,
        display_hint=display_hint,
    )


def _as_identity(value: Any) -> Identity:
    return value if isinstance(value, Identity) else normalize_identity(value)


def compare_identities(left: Any, right: Any) -> IdentityMatch:
    """Three-valued comparison of two recorded identities."""
    a = _as_identity(left)
    b = _as_identity(right)

    if not a.present or not b.present:
        return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)

    if a.form == b.form:
        if a.key == b.key:
            return IdentityMatch(MATCH_SAME, _FORM_BASIS[a.form], a, b)
        return IdentityMatch(MATCH_DIFFERENT, BASIS_NONE, a, b)

    forms = {a.form, b.form}

    # An object ID is opaque. Nothing here can tie it to a name or an address,
    # and pretending otherwise in either direction is a hole.
    if FORM_OBJECT_ID in forms:
        return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)

    if forms == {FORM_UPN, FORM_DISPLAY_NAME}:
        upn, display = (a, b) if a.form == FORM_UPN else (b, a)
        candidates = {name_key(upn.local)}
        if upn.display_hint:
            candidates.add(name_key(upn.display_hint))
        if display.key in candidates:
            return IdentityMatch(MATCH_SAME, BASIS_UPN_DISPLAY_HEURISTIC, a, b)
        # Not `different`: a display name that does not tokenize to the UPN
        # prefix is exactly the case this module cannot decide.
        return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)

    if forms == {FORM_DOWN_LEVEL, FORM_UPN}:
        down, upn = (a, b) if a.form == FORM_DOWN_LEVEL else (b, a)
        if name_key(down.local) == name_key(upn.local):
            return IdentityMatch(MATCH_SAME, BASIS_DOWN_LEVEL_HEURISTIC, a, b)
        return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)

    if forms == {FORM_DOWN_LEVEL, FORM_DISPLAY_NAME}:
        down, display = (a, b) if a.form == FORM_DOWN_LEVEL else (b, a)
        if name_key(down.local) == display.key:
            return IdentityMatch(MATCH_SAME, BASIS_DOWN_LEVEL_HEURISTIC, a, b)
        return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)

    return IdentityMatch(MATCH_UNRESOLVED, BASIS_NONE, a, b)


def same_principal(left: Any, right: Any) -> IdentityMatch:
    """Alias that reads correctly at the call site of a duties check."""
    return compare_identities(left, right)


@dataclass(frozen=True)
class MembershipResult:
    """Whether an approver is in a member list, and on what evidence."""

    authorized: bool
    matched_member: str = ""
    basis: str = BASIS_NONE
    # Members that matched only on a heuristic. Never authorized, but reported
    # so an operator can see the fix is to record consistent identity forms
    # rather than to widen the check.
    weak_candidates: Tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"authorized": self.authorized, "basis": self.basis}
        if self.matched_member:
            payload["matched_member"] = self.matched_member
        if self.weak_candidates:
            payload["weak_candidates"] = list(self.weak_candidates)
        return payload


def resolve_membership(approver: Any, members: Iterable[Any]) -> MembershipResult:
    """Authorize only on a strong match. A heuristic match never authorizes."""
    identity = normalize_identity(approver)
    if not identity.present:
        return MembershipResult(False)

    weak: list[str] = []
    for member in members:
        match = compare_identities(identity, member)
        if match.verdict != MATCH_SAME:
            continue
        if match.strong:
            return MembershipResult(True, str(member).strip(), match.basis)
        weak.append(str(member).strip())
    return MembershipResult(False, weak_candidates=tuple(weak))
