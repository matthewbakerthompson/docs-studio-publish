# PAT-001 Standard API Integration Pattern

`PAT-001` is the first Backstage pilot pattern for `ArchitectureMethod`.

This TechDocs page is intentionally lightweight. The canonical pattern remains in:

- `DocsStudio/EAFoundations/Patterns/PAT-001_standard_api_integration.v1.md`
- `docs/standards/patterns/PAT-001_standard_api_integration.v1.md`

## Intent

Use this pattern to implement a governed, observable integration between two internal systems using a versioned API contract.

## When To Use

- You are creating or changing a system-to-system integration.
- The integration can be represented as an API-style interface with clear consumer and producer ownership.

## Do Not Use When

- The integration is primarily batch file transfer.
- The integration is event streaming or pub-sub.

## Required Metadata For The Pilot Template

- implementation owner and contact
- consumer and producer system IDs
- interface ID, status, protocol, frequency, and direction
- data classification and auth method
- contract reference and version
- timeout, retry, and idempotency approach
- dashboard, alert, and runbook links
- waiver metadata when a control cannot be met directly

## Standards Traceability

The pilot template is designed to help teams capture the fields needed for these core standards:

- `INT-01`
- `INT-02`
- `INT-03`
- `INT-04`
- `INT-05`
- `INT-06`
- `INT-07`
- `INT-08`
- `INT-11`
- `APP-06`
- `SEC-01`

## Backstage Pilot Split

- TechDocs preserves pattern narrative, applicability, and traceability.
- Scaffolder captures the repeated implementation metadata in a structured starter record.
- Catalog entities provide owner, system, and API context for browsing.

## Pilot Notes

- Backstage is not the source of truth for this pattern.
- Teams should commit generated pattern application records to Git.
- The seed entities in this pilot are placeholders until automated transformation from canonical metadata is available.
