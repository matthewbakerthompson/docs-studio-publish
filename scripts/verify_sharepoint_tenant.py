"""
SharePoint tenant verification entry point.

A thin forwarder to ``docs-studio-publish verify-tenant``, matching the shape of
``scripts/sharepoint_connector.py``: operators and pipeline steps in this repo
invoke scripts, while all the logic lives in the package so there is exactly one
implementation to test.

Read-only by default. Nothing on the site changes unless ``--write`` is passed.

  # See whether the credential, the site, and page listing work. Writes nothing.
  python scripts\\verify_sharepoint_tenant.py --config <config.json>

  # Settle the write assumptions against a scratch site.
  python scripts\\verify_sharepoint_tenant.py --config <config.json> `
    --site-url https://contoso.sharepoint.com/sites/gov-scratch --write

  # Machine-readable, with the full report kept as evidence.
  python scripts\\verify_sharepoint_tenant.py --config <config.json> --write `
    --json --report artifacts\\tenant_verification.json

Exit codes:
  0  every phase that ran passed and no assumption was refuted
  1  a phase failed, or an assumption was refuted and configuration must change
  2  cleanup did not finish; the report names what to remove by hand

See docs/sharepoint_tenant_verification.md for the runbook.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a live SharePoint site against the publishing assumptions."
    )
    parser.add_argument("--config", required=True, help="Path to doc_system_config.v1.json")
    parser.add_argument(
        "--target",
        default="sharepoint_site",
        help="Configuration section to read, as publishing.<target>.",
    )
    parser.add_argument("--site-url", default="", help="Verify this site instead of the configured one.")
    parser.add_argument("--write", action="store_true", help="Opt in to the write phases.")
    parser.add_argument(
        "--allow-populated-site",
        action="store_true",
        help="Override the guard that refuses to write to a site with existing content.",
    )
    parser.add_argument("--max-existing-pages", type=int, default=None)
    parser.add_argument("--skip-home-page", action="store_true")
    parser.add_argument("--skip-menu-state", action="store_true")
    parser.add_argument("--keep-scratch-page", action="store_true")
    parser.add_argument("--report", default="", help="Write the full report as JSON.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    from docs_studio_publish.cli import main as publish_cli_main

    forwarded = ["verify-tenant", "--config", args.config, "--target", args.target]
    if args.site_url:
        forwarded.extend(["--site-url", args.site_url])
    if args.max_existing_pages is not None:
        forwarded.extend(["--max-existing-pages", str(args.max_existing_pages)])
    if args.report:
        forwarded.extend(["--report", args.report])
    for flag, enabled in (
        ("--write", args.write),
        ("--allow-populated-site", args.allow_populated_site),
        ("--skip-home-page", args.skip_home_page),
        ("--skip-menu-state", args.skip_menu_state),
        ("--keep-scratch-page", args.keep_scratch_page),
        ("--json", args.json),
    ):
        if enabled:
            forwarded.append(flag)

    return publish_cli_main(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
