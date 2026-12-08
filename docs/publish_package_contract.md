# Docs Studio Publish Package Contract

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

This contract defines the portable Docs Studio publish package and the command workflow used to build, validate, dry-run, and publish it.

## Workflow

The publish workflow is:

`source docs + config -> publish package -> validate/dry-run -> SharePoint publish -> evidence manifest`

Source documentation and a doc system config are bundled into a publish package. The package is validated locally, optionally dry-run against the intended SharePoint folder, then published through Microsoft Graph. Each validation, dry-run, or publish operation can emit evidence for audit and support.

## Package Manifest

Each publish package must contain `sharepoint_manifest.v1.json` at the package directory root.

Required manifest fields:

- `version`: Manifest schema version.
- `package_type`: Package type identifier. The SharePoint upload bundle uses `sharepoint_upload_bundle`.
- `bundle_hash_sha256`: Deterministic SHA-256 hash for the package file set.
- `files`: Array of relative file paths included in the package.

Every file listed in `files` must exist relative to the package directory. Manifest file entries must be relative paths and must not include unsafe traversal segments such as `..`.

The `bundle_hash_sha256` must match the deterministic package hash calculated from the listed files. Validation fails when the manifest hash is malformed or stale.

## CLI Commands

Run commands from the repository root in PowerShell.

Use `.\config\publish.config.json` for build commands because it is the full Docs Studio build config. `.\examples\doc_system_config.sample.json` is a SharePoint publish-settings sample for validate, dry-run, and publish workflows; it is not a complete build config.

Build a package:

```powershell
python -m docs_studio_publish.cli build --config .\config\publish.config.json --json
```

Validate a package:

```powershell
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run a SharePoint publish:

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Override the configured remote folder for a dry-run command:

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --remote-folder "DocsStudio/Preview" --json
```

Publish to SharePoint:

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

Override the configured remote folder for a publish command by adding `--remote-folder` to the publish command inside the `try` block:

```powershell
python -m docs_studio_publish.cli publish --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --remote-folder "DocsStudio/Release" --json
```

Dry-run does not require credentials or network access. Live publish requires `requests`, a client secret in the configured environment variable, and an Azure app registration with the needed Microsoft Graph permissions.

The `dry-run` and `publish` commands both support `--remote-folder`. When supplied, it overrides `publishing.sharepoint.remote_folder` from the config for that command only. Remote folder paths are normalized for SharePoint and reject unsafe traversal segments. Use simple relative paths such as `DocsStudio/Published`.

## Evidence Shape

Validation, dry-run, and publish evidence is a JSON object with this shape:

- `generated_at`: UTC timestamp for evidence creation.
- `mode`: Operation mode, such as `validate`, `dry-run`, or `publish`.
- `status`: Operation status, such as `ok` or `failed`.
- `package`: Validated package metadata, including package directory, manifest path, version, package type, bundle hash, files, and file count.
- `target`: SharePoint target information, including site URL, document library, and remote folder when applicable.
- `files`: Per-file validation, dry-run, or upload details.
- `errors`: Stable error objects with `code`, `message`, and optional `details`.

Default evidence files are written under the package `publish_evidence\` directory:

- `publish_evidence\dry_run.json`
- `publish_evidence\publish.json`

The CLI `--evidence` option may be used to write evidence to another path.

## Error Codes

Callers should treat these error codes as stable contract values:

- `publish_config_missing`: Missing, malformed, or invalid publish configuration.
- `publish_error`: Generic publish error base for unexpected shared CLI/API failures.
- `publish_secret_missing`: Missing client secret environment variable for live publish.
- `manifest_validation_error`: Missing or invalid manifest, missing package file, unsafe manifest file entry, or bundle hash mismatch.
- `sharepoint_auth_error`: Microsoft Graph authentication failed or authentication was required before the client was authenticated.
- `sharepoint_target_error`: SharePoint site or document library resolution failed.
- `sharepoint_upload_error`: SharePoint upload failed or the remote path is unsafe.

## Exportable File Set

The publish package feature is intended to be exportable with this file set:

- `docs_studio_publish\`
- `scripts\sharepoint_connector.py`
- `examples\doc_system_config.sample.json`
- `docs\sharepoint_publish_runbook.md`
- `docs\publish_package_contract.md`
- `scripts\testing\publish\`

Keep this set together when copying the publish tooling into another repository or release bundle so the CLI, connector, docs, sample config, and publish tests remain aligned.
