---
standard_id: VEND-05
title: "Exit plans must exist for critical external dependencies"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03, SRC-03]
reference_ids: [NIST800-161r1, COBIT2019-APO10, ITIL4-SUPM]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Exit/portability plan exists for critical dependencies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-05.v1}}
## 1. Standard Statements

- Exit or offboarding plans must be documented for critical external dependencies; plans must be actionable.
- Exit plans must be tested or reviewed on a defined cadence; test or review outcomes must be recorded.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical external dependencies are established, exit plans are created or updated, or exit plan testing or review is performed.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit
- SRC-03 — Favor consistent approaches across the enterprise

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway has an exit plan covering data extraction, alternative provider evaluation, migration timeline, and fallback. The plan was reviewed in a tabletop exercise last year. The CRM exit plan includes data portability steps and was validated during a contract renewal. Evidence includes exit/portability plan references for critical dependencies.

**Non-Compliant Example:** A critical billing SaaS has no exit plan; when the vendor announced a price increase and service reduction, the organization had no migration path. Data extraction procedures are undocumented. No exit plan testing or review has occurred. Auditors find no evidence of exit plans for critical external dependencies.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical external dependencies are established; exit plans are created or updated; or exit plan testing or review is performed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Exit/portability plan exists for critical dependencies

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03
- SRC-03

#### 5.2.2 Related Standard

APP-09, INT-12, VEND-09, VEND-10, VEND-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
