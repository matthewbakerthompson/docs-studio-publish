---
standard_id: OPS-12
title: "Operational documentation should be discoverable for critical services"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03]
reference_ids: [NIST800-53r5-IR-8, NIST800-53r5-CP-2, COBIT2019-DSS01, DMBOK2-DCM]
required_fields: []
evidence_types: [Link]
verification_summary: "Runbook references exist and are current for critical services"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-12.v1}}
## 1. Standard Statements

- Operational documentation (runbooks, escalation, dependencies) must be documented and discoverable for critical services.
- Documentation must be reviewed for accuracy when significant operational changes occur; review must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical services are deployed, perational documentation is created or updated, or significant operational changes occur that affect runbooks or procedures.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API has runbooks, escalation paths, and dependency notes in a central wiki linked from the asset catalog. Documentation was updated when a new dependency was added last quarter. On-call engineers can find and use the documentation during incidents. Evidence includes runbook links and review timestamps for the last 12 months.

**Non-Compliant Example:** A critical CRM has runbooks in a deprecated SharePoint folder that no one knows to check. Documentation is outdated; it references a retired monitoring tool. During an incident, responders rely on tribal knowledge. A new team member cannot find operational documentation. No review has occurred when significant changes were made.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical services are deployed; operational documentation is created or updated; or significant operational changes occur that affect runbooks or procedures.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Runbook references exist and are current for critical services

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-IR-8** (NIST) -- IR-8 Incident Response Plan -- Requires incident response plan creation/maintenance/testing; supports runbook/IR plan evidence.
- **NIST800-53r5-CP-2** (NIST) -- CP-2 Contingency Plan -- Requires contingency planning aligned to mission/business; supports DR/BCP standards.
- **COBIT2019-DSS01** (COBIT) -- DSS01 Managed Operations -- Coordinates and executes operational procedures to deliver IT services; supports monitoring, logging, capacity planning, and operational documentation.
- **DMBOK2-DCM** (DAMA) -- Ch. 9 — Document and Content Management -- Defines practices for managing the lifecycle of documents, records, and unstructured content; supports retention, evidence, versioning, and discoverability.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03

#### 5.2.2 Related Standard

APP-01, OPS-02, OPS-03, OPS-04, GOV-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
