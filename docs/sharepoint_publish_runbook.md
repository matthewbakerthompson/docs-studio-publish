# Docs Studio SharePoint Publish Runbook

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

This runbook describes how to validate a Docs Studio publish package, preview the SharePoint upload, and publish the package through Microsoft Graph.

## Purpose

Use the Docs Studio publish workflow when source documentation needs to be bundled, checked, and uploaded to a SharePoint document library with evidence for audit and troubleshooting. The dry-run command validates the package and planned remote paths without credentials or network access. The live publish command uses Microsoft Graph to upload each manifest-listed file and writes an evidence manifest.

## Prerequisites

- Python 3.11 or later, with the pinned dependency set installed. `requirements/runtime.txt` is the smallest set that can publish; `requirements/dev.txt` is the developer set. See `CONTRIBUTING.md` for the install commands.
- A Docs Studio publish package containing `sharepoint_manifest.v1.json`, typically built from the full Docs Studio config at `.\config\publish.config.json`.
- A publish config such as `.\examples\doc_system_config.sample.json`. The sample config is a SharePoint publish-settings sample, not a complete Docs Studio build config.
- An Azure app registration authorized for Microsoft Graph application permissions that can read the target site and write files to the target document library.
- A client secret stored in the environment variable named by `publishing.sharepoint.credential_env_var`, for example `SHAREPOINT_CLIENT_SECRET`.

The app registration, the permission grants, and the secret are portal work.
[`setup_checklist.md`](setup_checklist.md#phase-1--identity-and-permissions) is
the ordered list of who does each one and what breaks until they have.

## Dry Run

Run from the repository root after the publish package has been built:

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run validates the package manifest, confirms every manifest file exists relative to the package directory, checks that the deterministic `bundle_hash_sha256` matches the package contents, and previews SharePoint remote paths. Dry-run does not require SharePoint credentials, `requests`, or network access.

Use `--remote-folder` to override `publishing.sharepoint.remote_folder` for one dry-run command:

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --remote-folder "DocsStudio/Preview" --json
```

Remote folder paths reject unsafe traversal segments. Do not use absolute paths, empty path segments, `.`, or `..` in `remote_folder` or manifest file names.

## Live Publish

The HTTP client a live publish needs is part of the pinned dependency set, so
there is nothing extra to install — `requirements/runtime.txt` carries it, and
that is what the `Publish` stage installs. Do not `pip install requests` on its
own: an unpinned, unhashed package in the environment that holds the tenant
credential is the situation the lock files exist to prevent.

Read the client secret from a secure prompt, set it only for the current process environment, run publish, and clear it after the command finishes:

```powershell
$secureSecret = Read-Host "SharePoint client secret" -AsSecureString
$env:SHAREPOINT_CLIENT_SECRET = [System.Net.NetworkCredential]::new("", $secureSecret).Password
try {
  python -m docs_studio_publish.cli publish --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --json
}
finally {
  Remove-Item Env:\SHAREPOINT_CLIENT_SECRET -ErrorAction SilentlyContinue
  $secureSecret = $null
}
```

The publish command validates the config, reads the client secret from the configured environment variable, authenticates to Microsoft Graph, resolves the target SharePoint site and document library, and uploads each file listed by the manifest.

Add `--remote-folder` to the publish command inside the `try` block to override `publishing.sharepoint.remote_folder` for that command:

```powershell
python -m docs_studio_publish.cli publish --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --remote-folder "DocsStudio/Release" --json
```

## Evidence

By default, command evidence is written inside the package under `publish_evidence\`:

- `publish_evidence\dry_run.json` for dry-run.
- `publish_evidence\publish.json` for live publish.

Use `--evidence` to write evidence to a different path:

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --evidence .\artifacts\publish_evidence\dry_run.json --json
```

Evidence includes the generated timestamp, mode, status, validated package metadata, target SharePoint settings, per-file results, and errors.

## Troubleshooting

`publish_config_missing`: The config file is invalid JSON, has invalid sections or field types, or is missing fields required for the requested mode. Confirm `publishing.sharepoint.document_library` is set for dry-run and `tenant_id`, `client_id`, `site_url`, `document_library`, and `credential_env_var` are set for live publish.

`publish_error`: A generic publish failure from the shared CLI/API error base. Check the `message` and `details` fields for the specific failure context.

`publish_secret_missing`: The environment variable named by `credential_env_var` is unset or empty. Set it in the current PowerShell session before publishing.

`manifest_validation_error`: The package manifest is missing, invalid JSON, missing required fields, lists unsafe or missing files, or has a `bundle_hash_sha256` that does not match the deterministic package hash. Rebuild the package and validate again.

`sharepoint_auth_error`: Microsoft Graph authentication failed or a publish step required authentication before the client was authenticated. Check the tenant ID, client ID, client secret, Graph permissions, and admin consent.

`sharepoint_target_error`: Microsoft Graph could not resolve the configured site or document library. Check the `site_url`, `document_library`, app registration permissions, and admin consent.

`sharepoint_upload_error`: A file upload failed or the remote path was unsafe. Check remote folder traversal segments, retry settings, file sizes, Graph throttling responses, and SharePoint write permissions.
