---
standard_id: GOV-04
title: "Governance evidence must be retained for auditability"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [DEA-02, SRD-03]
reference_ids: [NIST800-53r5-AU-2, NIST800-53r5-AU-6, ISO15489-1-2016, COBIT2019-MEA01, DMBOK2-DCM, NISTCSF2-GV.OC, ISO38500-2024]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Evidence retention policy exists; artifacts retrievable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-04.v1}}
## 1. Standard Statements

- Governance and compliance evidence must be retained per defined retention periods for audit and learning.
- Evidence must be indexed and retrievable within the required timeframe; retrieval capability must be verified periodically.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when evidence is created, etention policies are defined, or audits or reviews are conducted.

This standard exists to operationalize the following architectural principles:

- DEA-02 — Ensure data is understandable, discoverable, and traceable
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** Evaluation records, permit decisions, and waiver approvals are stored in a governance system with retention rules. An auditor requests evidence for a change from 18 months ago. The records are retrieved within the SLA. Post-incident reviews use historical evidence to identify patterns.

**Non-Compliant Example:** A team stores evaluation outcomes in a shared drive with no retention policy. After a reorg, the drive is purged. An audit cannot verify that a critical change was evaluated. The organization cannot demonstrate compliance for the period.

## 3. Applicability

This standard applies to all governance and compliance evidence. It applies when: evidence is created; retention policies are defined; or audits or reviews are conducted. Compliance is required for evidence supporting standards evaluation, permitting, and waivers.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence retention policy exists; artifacts retrievable

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AU-2** (NIST) -- AU-2 Event Logging -- Defines requirements to identify/select events to log and review/update logging needs.
- **NIST800-53r5-AU-6** (NIST) -- AU-6 Audit Record Review Analysis and Reporting -- Requires regular review/analysis/reporting of audit records; supports monitoring/alerting expectations.
- **ISO15489-1-2016** (ISO) -- ISO 15489-1:2016 -- Records management principles covering retention/disposition responsibilities; supports DATA-08.
- **COBIT2019-MEA01** (COBIT) -- MEA01 Managed Performance and Conformance Monitoring -- Monitors processes and services for conformance to performance standards; supports continuous compliance verification, evidence retention, and measurable standards.
- **DMBOK2-DCM** (DAMA) -- Ch. 9 — Document and Content Management -- Defines practices for managing the lifecycle of documents, records, and unstructured content; supports retention, evidence, versioning, and discoverability.
- **NISTCSF2-GV.OC** (NIST) -- GV.OC — Organizational Context -- Understanding the organization's mission, stakeholder expectations, and dependencies to inform risk management decisions; supports governance context and standards ownership.
- **ISO38500-2024** (ISO) -- ISO/IEC 38500:2024 -- Provides principles for effective, efficient, and acceptable use of IT; establishes a framework for governance of IT covering evaluation, direction, and monitoring.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- SRD-03

#### 5.2.2 Related Standard

GOV-03, GOV-06, GOV-08, GOV-10, SEC-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
