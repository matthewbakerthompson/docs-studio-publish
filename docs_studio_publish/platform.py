"""The platform profile: which repository host the governance repository is on.

The governance repository keeps a `platform.yaml`, found through the
`paths.platform` entry of its `governance.yaml`. It names the host, so nothing
in this toolchain assumes one. The gate and the pipeline ask this module for
the host, the host's API address and the link to a pull request.

    python -m docs_studio_publish.platform get repository.host --governance-root DIR
    python -m docs_studio_publish.platform pull-request-url --governance-root DIR \\
        --number N --repository R [--collection-uri C --project P]
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence
from urllib.parse import quote

import yaml

from .governance_repo import GovernanceRepoError, load_manifest

HOST_AZURE_REPOS = "azure_repos"
HOST_GITHUB = "github"
HOSTS = (HOST_AZURE_REPOS, HOST_GITHUB)
PLATFORM_FORMAT = "platform-profile/1"

_TOP_LEVEL_KEYS = ("format", "repository")
_REPOSITORY_KEYS = ("host", "web_url", "api_url")


class PlatformError(ValueError):
    """The platform profile could not be found or is not usable."""


@dataclass(frozen=True)
class Platform:
    host: str
    web_url: str = ""
    api_url: str = ""

    def get(self, dotted_key: str) -> str:
        values = {
            "repository.host": self.host,
            "repository.web_url": self.web_url,
            "repository.api_url": self.api_url,
        }
        if dotted_key not in values:
            raise PlatformError(f"unknown platform key {dotted_key!r}; known keys: {', '.join(values)}")
        return values[dotted_key]

    def pull_request_url(
        self, number: int, *, repository: str, collection_uri: str = "", project: str = ""
    ) -> str:
        """The link to a pull request on this host."""
        if self.host == HOST_GITHUB:
            return f"{self.web_url}/{repository}/pull/{number}"
        base = collection_uri.strip().rstrip("/")
        if not base or not project:
            raise PlatformError(
                "an Azure Repos pull-request link needs the collection URI and the project"
            )
        return f"{base}/{quote(project)}/_git/{quote(repository)}/pullrequest/{number}"


def _is_placeholder(value: str) -> bool:
    return value.startswith("<") and value.endswith(">")


def _text(value: Any, key: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise PlatformError(f"platform profile: {key} must be text")
    text = value.strip()
    if _is_placeholder(text):
        raise PlatformError(f"platform profile: {key} still holds a placeholder, {text}; fill it in")
    return text


def _contained(root: Path, value: str) -> Path:
    """The profile path, which must stay inside the governance repository.

    The profile decides where the bearer token is sent, so the pointer to it
    may not reach outside the repository whose changes are approved.
    """
    text = value.strip()
    unix_absolute = text.startswith(("/", "\\"))
    drive = len(text) > 1 and text[1] == ":" and text[0].isalpha()
    candidate = (root / text).resolve()
    root_resolved = root.resolve()
    if unix_absolute or drive or Path(text).is_absolute() or (
        candidate != root_resolved and root_resolved not in candidate.parents
    ):
        raise PlatformError(
            f"paths.platform is {value!r}, which is not inside the governance repository; "
            "it must be a relative path inside it, such as platform.yaml"
        )
    return candidate


def load_platform(governance_root: os.PathLike | str) -> Platform:
    try:
        manifest = load_manifest(governance_root)
    except GovernanceRepoError as exc:
        raise PlatformError(str(exc)) from exc
    raw = manifest.paths.get("platform")
    if raw in (None, ""):
        nl = chr(10)
        raise PlatformError(nl.join([
            f"{manifest.root / 'governance.yaml'} sets no paths.platform. Add this line under paths: in governance.yaml",
            "  platform: platform.yaml",
            "and create platform.yaml at the root of the governance repository with",
            f"  format: {PLATFORM_FORMAT}",
            "  repository:",
            "    host: azure_repos",
        ]))
    path = _contained(manifest.root, str(raw))
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise PlatformError(f"paths.platform points at {manifest.rel('platform')}, which does not exist") from exc
    except yaml.YAMLError as exc:
        raise PlatformError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PlatformError(f"{path} must be a mapping")

    unknown = sorted(set(data) - set(_TOP_LEVEL_KEYS))
    if unknown:
        raise PlatformError(f"{path}: unknown top-level key(s) {', '.join(map(str, unknown))}")
    if data.get("format") != PLATFORM_FORMAT:
        raise PlatformError(f"{path}: format must be {PLATFORM_FORMAT}, found {data.get('format')!r}")
    repository: Optional[Mapping[str, Any]] = data.get("repository")
    if not isinstance(repository, dict):
        raise PlatformError(f"{path}: repository must be a mapping")
    unknown = sorted(set(repository) - set(_REPOSITORY_KEYS))
    if unknown:
        raise PlatformError(f"{path}: unknown repository key(s) {', '.join(map(str, unknown))}")

    host = _text(repository.get("host"), "repository.host")
    if host not in HOSTS:
        raise PlatformError(
            f"{path}: repository.host must be one of {' or '.join(HOSTS)}, found {host!r}"
        )
    web_url = _text(repository.get("web_url"), "repository.web_url").rstrip("/")
    api_url = _text(repository.get("api_url"), "repository.api_url").rstrip("/")
    if host == HOST_GITHUB:
        for key, value in (("repository.web_url", web_url), ("repository.api_url", api_url)):
            if not value:
                raise PlatformError(f"{path}: host github needs {key}")
    return Platform(host=host, web_url=web_url, api_url=api_url)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m docs_studio_publish.platform")
    sub = parser.add_subparsers(dest="command", required=True)
    get = sub.add_parser("get", help="print one profile value")
    get.add_argument("key")
    get.add_argument("--governance-root", required=True)
    pr = sub.add_parser("pull-request-url", help="print the link to a pull request")
    pr.add_argument("--governance-root", required=True)
    pr.add_argument("--number", required=True, type=int)
    pr.add_argument("--repository", required=True)
    pr.add_argument("--collection-uri", default="")
    pr.add_argument("--project", default="")
    args = parser.parse_args(argv)
    try:
        profile = load_platform(args.governance_root)
        if args.command == "get":
            print(profile.get(args.key))
        else:
            print(profile.pull_request_url(
                args.number, repository=args.repository,
                collection_uri=args.collection_uri, project=args.project,
            ))
    except PlatformError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
