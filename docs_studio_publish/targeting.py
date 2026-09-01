"""Where a publish is actually going, and how it is allowed to be redirected.

The problem this solves
-----------------------
`docs/single_source/doc_system_config.v1.json` is a tracked file. It carries
`tenant_id`, `client_id`, and `site_url`, so pointing a publish at a scratch
site meant editing it -- which in a governed repository means a commit, a pull
request, and a governance approval, in order to run a test. That is a cost
nobody pays twice, so in practice the test does not get run.

The mechanism
-------------
Three explicit command-line flags on `dry-run` and `publish`: `--site-url`,
`--tenant-id`, and `--client-id`. Nothing else redirects a publish.

Environment variables were rejected as the mechanism, and the reason is
specific rather than stylistic. The governed pipeline's publish step reads its
secret from a variable group, and a variable group can be edited by anyone with
project permissions without touching a file anyone reviews. An environment
variable that could redirect the destination would therefore be an unreviewed
way to change where approved governance content lands. A command-line flag can
only appear in `azure-pipelines/governance-approval.yml`, which is in the
repository and goes through the same review as the content.

An untracked overlay file was rejected for the same reason plus one more: it is
invisible in review *and* invisible in the build log, which is the worst
combination for something whose whole job is to be auditable after the fact.

The obvious weakness of flags -- forgetting one of several on a single
invocation -- is closed by construction rather than by adding a file. A partial
override cannot produce an incoherent target, because any override must supply
`--site-url` and that site must differ from the configured one. There is no
reachable state in which the credential moved and the destination did not.

Two properties that are not negotiable
--------------------------------------
**A production publish cannot silently use an override.** Overrides come only
from `argv`; supplying any of them forces the effective environment to
`non_production` regardless of what the configuration says; the effective target
is printed as a banner on stderr and carried in the result and in publish
evidence. A build log therefore always names the destination, and a redirected
run cannot be mistaken for the production publish of record.

**An override cannot be a way around governance.** It changes the destination
and never the content, and the set of destinations it may reach is itself a
tracked, reviewed configuration value (`override_allowed_site_prefixes`). See
`docs/publish_targets.md` for the full argument.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .errors import PublishConfigError

ENVIRONMENT_PRODUCTION = "production"
ENVIRONMENT_NON_PRODUCTION = "non_production"
ENVIRONMENTS: Tuple[str, ...] = (ENVIRONMENT_PRODUCTION, ENVIRONMENT_NON_PRODUCTION)

# The three values that decide which tenant, which application, and which site a
# publish reaches. Nothing else is overridable: `document_library`,
# `page_name_prefix` and the rest shape *what* is written, and changing those
# from a command line would make a scratch run produce output that is not
# comparable with a production run.
OVERRIDABLE_FIELDS: Tuple[str, ...] = ("site_url", "tenant_id", "client_id")

# Written into the resolved section by this module, never read from the config
# file. Stripped from the authored section first, so a hand-edited config cannot
# claim a run was overridden when it was not, or claim it was not when it was.
RESOLVER_OWNED_KEYS: Tuple[str, ...] = ("overridden_fields",)

DESTINATION_UNRESTRICTED = "unrestricted"
DESTINATION_PREFIX_ALLOWLIST = "prefix_allowlist"


@dataclass(frozen=True)
class TargetOverride:
    """The redirect a single invocation asked for, straight from `argv`."""

    site_url: str = ""
    tenant_id: str = ""
    client_id: str = ""

    @classmethod
    def from_args(cls, args: Any) -> "TargetOverride":
        return cls(
            site_url=str(getattr(args, "site_url", "") or "").strip(),
            tenant_id=str(getattr(args, "tenant_id", "") or "").strip(),
            client_id=str(getattr(args, "client_id", "") or "").strip(),
        )

    @property
    def requested(self) -> Dict[str, str]:
        return {
            name: value
            for name, value in (
                ("site_url", self.site_url),
                ("tenant_id", self.tenant_id),
                ("client_id", self.client_id),
            )
            if value
        }

    def __bool__(self) -> bool:
        return bool(self.requested)


@dataclass(frozen=True)
class TargetResolution:
    """Where this invocation is going, and how that was decided.

    Reaches the CLI banner, the command result, and the `target` block of
    publish evidence. Everything in it is a destination or a policy; no
    credential value passes through here.
    """

    target: str
    environment: str
    configured_environment: str
    environment_declared: bool
    configured_site_url: str
    effective_site_url: str
    overridden_fields: Tuple[str, ...] = ()
    destination_policy: str = DESTINATION_UNRESTRICTED
    allowed_site_prefixes: Tuple[str, ...] = ()

    @property
    def is_override(self) -> bool:
        return bool(self.overridden_fields)

    @property
    def is_production(self) -> bool:
        return self.environment == ENVIRONMENT_PRODUCTION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "environment": self.environment,
            "environment_declared": self.environment_declared,
            "configured_environment": self.configured_environment,
            "configured_site_url": self.configured_site_url,
            "effective_site_url": self.effective_site_url,
            "overridden_fields": list(self.overridden_fields),
            "destination_policy": self.destination_policy,
            "allowed_site_prefixes": list(self.allowed_site_prefixes),
        }

    def banner_lines(self, *, mode: str) -> List[str]:
        """The block printed before a run, naming the destination unambiguously.

        Printed for every run, not only redirected ones. "This went to
        production" has to be as visible as "this did not", or a reader who sees
        no banner has to work out whether that means production or means the
        banner was not printed in that version.
        """
        verb = "DRY RUN" if mode == "dry-run" else "PUBLISH"
        destination = self.effective_site_url or "(no site configured)"
        lines = [
            "=" * 72,
            f"{verb} TARGET: {self.environment.upper()}  [{self.target}]",
            f"  destination: {destination}",
        ]
        if self.is_override:
            lines.append(
                "  overridden on the command line: "
                + ", ".join(self.overridden_fields)
            )
            lines.append(
                f"  configured destination was: "
                f"{self.configured_site_url or '(unset)'}"
            )
            lines.append(
                "  This run is NOT the production publish of record. Its evidence "
                "is marked non_production."
            )
        elif not self.environment_declared:
            lines.append(
                "  This target declares no `environment` in configuration and is "
                "treated as production."
            )
        lines.append("=" * 72)
        return lines


def resolve_target_section(
    section: Mapping[str, Any],
    override: TargetOverride,
    *,
    target_name: str,
    supports_override: bool = True,
) -> Tuple[Dict[str, Any], TargetResolution]:
    """Apply a command-line redirect to one `publishing.<target>` section.

    Returns the section a target should actually read, plus the record of how it
    was arrived at. Raises rather than degrading: a redirect that cannot be
    honoured exactly must not fall back to the configured production target.
    """
    resolved = {
        key: value for key, value in section.items() if key not in RESOLVER_OWNED_KEYS
    }

    configured_environment = _environment_of(resolved, target_name)
    environment_declared = "environment" in section and section.get("environment") is not None
    configured_site_url = str(resolved.get("site_url", "") or "").strip()
    allowed_prefixes = _allowed_site_prefixes(resolved, target_name)
    destination_policy = (
        DESTINATION_PREFIX_ALLOWLIST if allowed_prefixes else DESTINATION_UNRESTRICTED
    )

    requested = override.requested
    if not requested:
        resolved["environment"] = configured_environment
        resolved["overridden_fields"] = []
        return resolved, TargetResolution(
            target=target_name,
            environment=configured_environment,
            configured_environment=configured_environment,
            environment_declared=environment_declared,
            configured_site_url=configured_site_url,
            effective_site_url=configured_site_url,
            destination_policy=destination_policy,
            allowed_site_prefixes=allowed_prefixes,
        )

    if not supports_override:
        raise PublishConfigError(
            f"Target {target_name!r} has no tenant destination, so "
            f"{', '.join('--' + name.replace('_', '-') for name in sorted(requested))} "
            "cannot be applied to it. Destination overrides exist for the "
            "SharePoint targets only.",
            details={"target": target_name, "requested_overrides": sorted(requested)},
        )

    if not _override_allowed(resolved):
        raise PublishConfigError(
            f"publishing.{target_name} sets allow_target_override to false, so this "
            "target refuses to be redirected from the command line. That is how a "
            "governed production section is pinned. Unpinning it is a reviewed "
            "change to the configuration file, not a flag.",
            details={
                "target": target_name,
                "requested_overrides": sorted(requested),
                "allow_target_override": False,
            },
        )

    # An override must move the destination. Redirecting the tenant or the
    # application while leaving the site pointed at production is not a scratch
    # run: it is writing production content with a credential nobody reviewed,
    # which is the one shape of redirect that has to be impossible.
    if not override.site_url:
        raise PublishConfigError(
            "A target override must redirect the destination. Supply --site-url "
            "alongside "
            + ", ".join("--" + name.replace("_", "-") for name in sorted(requested))
            + ", so a run can never move the credential while still writing to the "
            "configured site.",
            details={
                "target": target_name,
                "requested_overrides": sorted(requested),
                "missing": ["site_url"],
            },
        )

    if _same_site(override.site_url, configured_site_url):
        raise PublishConfigError(
            "--site-url names the configured target, so it would redirect nothing "
            "while marking the run non-production. Drop the override to publish to "
            "the configured target, or name a different site.",
            details={
                "target": target_name,
                "site_url": override.site_url,
                "configured_site_url": configured_site_url,
            },
        )

    if allowed_prefixes and not _prefix_allowed(override.site_url, allowed_prefixes):
        raise PublishConfigError(
            "--site-url is outside the destinations this target may be redirected "
            "to. publishing." + target_name + ".override_allowed_site_prefixes is "
            "the reviewed list of legal non-production destinations; adding one is "
            "a pull request, which is what keeps an override from being able to "
            "send approved content anywhere at all.",
            details={
                "target": target_name,
                "site_url": override.site_url,
                "allowed_site_prefixes": list(allowed_prefixes),
            },
        )

    resolved.update(requested)
    # Forced, not derived. Whatever the configuration says, a redirected run is
    # not the governed production target, and nothing about the invocation can
    # argue otherwise.
    resolved["environment"] = ENVIRONMENT_NON_PRODUCTION
    resolved["overridden_fields"] = sorted(requested)

    return resolved, TargetResolution(
        target=target_name,
        environment=ENVIRONMENT_NON_PRODUCTION,
        configured_environment=configured_environment,
        environment_declared=environment_declared,
        configured_site_url=configured_site_url,
        effective_site_url=override.site_url,
        overridden_fields=tuple(sorted(requested)),
        destination_policy=destination_policy,
        allowed_site_prefixes=allowed_prefixes,
    )


def _environment_of(section: Mapping[str, Any], target_name: str) -> str:
    raw = section.get("environment")
    if raw is None or raw == "":
        # Undeclared means production. The safe reading of "nobody said" is the
        # one that refuses to treat an unclassified target as a scratch target.
        return ENVIRONMENT_PRODUCTION
    if not isinstance(raw, str) or raw.strip() not in ENVIRONMENTS:
        raise PublishConfigError(
            f"publishing.{target_name}.environment must be one of: "
            f"{', '.join(ENVIRONMENTS)}.",
            details={
                "target": target_name,
                "invalid_fields": ["environment"],
                "allowed": list(ENVIRONMENTS),
            },
        )
    return raw.strip()


def _override_allowed(section: Mapping[str, Any]) -> bool:
    raw = section.get("allow_target_override")
    if raw is None:
        # Default open, and deliberately so. Refusing by default would mean the
        # only way to run a scratch publish is to edit the tracked file, which is
        # the cost this whole mechanism exists to remove. The safety is not that
        # redirection is hard; it is that redirection is impossible to do
        # silently and impossible to aim at the production target.
        return True
    return raw is not False


def _allowed_site_prefixes(
    section: Mapping[str, Any], target_name: str
) -> Tuple[str, ...]:
    raw = section.get("override_allowed_site_prefixes")
    if raw is None:
        return ()
    if isinstance(raw, str):
        candidates: Sequence[Any] = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, (list, tuple)):
        candidates = raw
    else:
        raise PublishConfigError(
            f"publishing.{target_name}.override_allowed_site_prefixes must be a "
            "list of site URL prefixes.",
            details={
                "target": target_name,
                "invalid_fields": ["override_allowed_site_prefixes"],
            },
        )
    return tuple(
        str(candidate).strip().rstrip("/")
        for candidate in candidates
        if str(candidate).strip()
    )


def _prefix_allowed(site_url: str, prefixes: Sequence[str]) -> bool:
    candidate = site_url.strip().rstrip("/").lower()
    return any(candidate.startswith(prefix.lower()) for prefix in prefixes)


def _same_site(left: str, right: str) -> bool:
    """Compare two site URLs the way SharePoint does: case- and slash-insensitive."""
    return left.strip().rstrip("/").lower() == right.strip().rstrip("/").lower()
