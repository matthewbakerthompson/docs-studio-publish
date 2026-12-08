"""
Legacy SharePoint Document Library Connector entry point.

This wrapper preserves the historical invocation shape while delegating to
``docs_studio_publish.cli``:

  python scripts\\sharepoint_connector.py --config <config.json> --package-dir <dir>
  python scripts\\sharepoint_connector.py --config <config.json> --package-dir <dir> --remote-folder <folder>
  python scripts\\sharepoint_connector.py --config <config.json> --package-dir <dir> --dry-run --json

Configuration (in doc_system_config.v1.json):
  {
    "publishing": {
      "sharepoint": {
        "environment": "production",
        "tenant_id": "...",
        "client_id": "...",
        "site_url": "https://org.sharepoint.com/sites/architecture",
        "document_library": "Enterprise Architecture",
        "credential_env_var": "SHAREPOINT_CLIENT_SECRET",
        "remote_folder": "Architecture/Published"
      }
    }
  }

Prerequisites for live publish:
  - Azure AD App Registration with Sites.ReadWrite.All application permission
  - Client secret stored in environment variable
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="SharePoint Document Library Connector")
    ap.add_argument("--config", type=str, required=True, help="Path to doc_system_config.v1.json")
    ap.add_argument("--package-dir", type=str, required=True, help="Path to SharePoint package directory")
    ap.add_argument("--remote-folder", type=str, default="", help="Remote folder path in document library")
    ap.add_argument("--dry-run", action="store_true", help="Validate without uploading")
    ap.add_argument("--json", action="store_true", help="Emit structured JSON")
    args = ap.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    from docs_studio_publish.cli import main as publish_cli_main

    command = "dry-run" if args.dry_run else "publish"
    forwarded = [
        command,
        "--config",
        args.config,
        "--package-dir",
        args.package_dir,
    ]
    if args.remote_folder:
        forwarded.extend(["--remote-folder", args.remote_folder])
    if args.json:
        forwarded.append("--json")
    return publish_cli_main(forwarded)


if __name__ == "__main__":
    raise SystemExit(main())
