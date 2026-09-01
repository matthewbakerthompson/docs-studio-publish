---
standard_id: GOV-05
title: "Standards and reference catalogs must be versioned and reviewed"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-03]
reference_ids: [TOGAF10-PRINCIPLES, COBIT2019-APO03, ITIL4-ARCH, DMBOK2-DCM, NISTCSF2-GV.OC, ISO38500-2024]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Review cadence recorded; changes tracked"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-05.v1}}
## 1. Standard Statements

- Standards and reference catalogs must be versioned; review cadence must be defined and followed.
- External references must be kept current; outdated references must be updated or deprecated with documented rationale.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when new standards or reference catalogs are created, existing standards are modified, eview cadences are established or changed, or standards catalog ownership is transferred.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The EA team maintains the standards catalog in a version-controlled repository with semantic versioning (e.g., v1.2.0). Each standard has a documented review cadence (e.g., annual for low-severity, semi-annual for high-severity). The payment gateway integration standard was last reviewed on 2024-01-15; changes are logged in a changelog linked to the standard. Reference catalogs (e.g., application inventory, interface register) are refreshed quarterly and version-stamped.

**Non-Compliant Example:** A CRM migration project references "the current data classification standard" from a wiki page that has not been updated since 2021. The team inadvertently applies outdated retention rules, leading to over-retention of PII and a compliance finding. The standards catalog has no version history, so auditors cannot determine what guidance was in effect when the migration was designed.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: new standards or reference catalogs are created; existing standards are modified; review cadences are established or changed; or standards catalog ownership is transferred.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Review cadence recorded; changes tracked

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-PRINCIPLES** (TOGAF) -- Architecture Principles -- Defines architecture principles and the standard structure (name/statement/rationale/implications) used to make governance reviewable and durable.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **ITIL4-ARCH** (ITIL) -- Architecture Management practice -- Provides an understanding of all elements of the enterprise and how they interrelate; supports EA governance, standards management, and decision recording.
- **DMBOK2-DCM** (DAMA) -- Ch. 9 — Document and Content Management -- Defines practices for managing the lifecycle of documents, records, and unstructured content; supports retention, evidence, versioning, and discoverability.
- **NISTCSF2-GV.OC** (NIST) -- GV.OC — Organizational Context -- Understanding the organization's mission, stakeholder expectations, and dependencies to inform risk management decisions; supports governance context and standards ownership.
- **ISO38500-2024** (ISO) -- ISO/IEC 38500:2024 -- Provides principles for effective, efficient, and acceptable use of IT; establishes a framework for governance of IT covering evaluation, direction, and monitoring.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03

#### 5.2.2 Related Standard

GOV-01, GOV-06, GOV-08, GOV-12, INT-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
