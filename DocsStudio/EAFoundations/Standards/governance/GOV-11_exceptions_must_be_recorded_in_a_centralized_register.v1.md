---
standard_id: GOV-11
title: "Exceptions must be recorded in a centralized register"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRD-03]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO12, ISO31000-2018]
required_fields: []
evidence_types: [ReferenceId]
verification_summary: "Exception register exists and is used"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-11.v1}}
## 1. Standard Statements

- Exceptions and waivers must be recorded in the centralized register with expiry date and owner.
- The exception register must be reviewed on a defined cadence; expired or unresolved entries must be escalated for action.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when waivers or exceptions are granted, the exception register is reviewed, or exception records are updated or closed.

This standard exists to operationalize the following architectural principles:

- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** All approved waivers are recorded in the centralized exception register with standard ID, system, justification, expiry date, and owner. A quarterly review identifies 3 expired exceptions; one is extended with ARB approval, two are remediated. The register is auditable and linked to the systems catalog. An auditor can trace all active exceptions and their remediation status.

**Non-Compliant Example:** Waivers are approved via email and stored in individual project folders. No centralized register exists. An expired waiver for a critical system's logging standard was never remediated; the system remains non-compliant. During an audit, the organization cannot produce a complete list of exceptions or their status. Multiple teams hold overlapping waivers for the same standard without coordination.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: waivers or exceptions are granted; the exception register is reviewed; or exception records are updated or closed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Exception register exists and is used

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-APO12** (COBIT) -- APO12 Managed Risk -- Identifies, assesses, and reduces IT-related risk within tolerance levels; supports threat modeling, vulnerability management, and waiver governance.
- **ISO31000-2018** (ISO) -- ISO 31000:2018 -- Provides principles, framework, and process for managing risk; supports threat modeling, waiver governance, and risk-based architectural decision-making.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-03

#### 5.2.2 Related Standard

GOV-02, GOV-03, GOV-04, GOV-08, SEC-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
