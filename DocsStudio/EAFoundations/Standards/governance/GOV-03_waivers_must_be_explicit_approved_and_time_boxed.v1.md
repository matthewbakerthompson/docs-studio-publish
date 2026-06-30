---
standard_id: GOV-03
title: "Waivers must be explicit approved and time-boxed"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRD-03, BSA-03]
reference_ids: [COBIT2019-APO12, NISTCSF2-GV.RM, ISO31000-2018]
required_fields: []
evidence_types: [ReferenceId]
verification_summary: "Waiver record includes approver + expiry"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-03.v1}}
## 1. Standard Statements

- Waivers must be explicitly approved by the designated role and include an expiry date; approval must be evidenced.
- Expired waivers must trigger re-evaluation or remediation; status must be tracked in the exception register.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when waivers are requested, waivers are approved, or waivers approach or pass expiry.

This standard exists to operationalize the following architectural principles:

- SRD-03 — Make risk explicit and understandable
- BSA-03 — Make trade-offs explicit

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A team receives a waiver for missing encryption-at-rest on a legacy database. The waiver record includes the ARB approver, expiry date (90 days), and remediation plan. Before expiry, the team implements encryption and the waiver is closed. The record remains for audit.

**Non-Compliant Example:** A team obtains verbal approval to skip a standard. No waiver record exists. Six months later, an auditor asks for evidence. The team cannot produce it. The waiver is treated as non-compliant, and the underlying gap must be remediated or a formal waiver obtained retroactively.

## 3. Applicability

This standard applies to all standards waivers. It applies when: waivers are requested; waivers are approved; or waivers approach or pass expiry. Compliance is required for every waiver to be valid.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Waiver record includes approver + expiry

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **COBIT2019-APO12** (COBIT) -- APO12 Managed Risk -- Identifies, assesses, and reduces IT-related risk within tolerance levels; supports threat modeling, vulnerability management, and waiver governance.
- **NISTCSF2-GV.RM** (NIST) -- GV.RM — Risk Management Strategy -- Establishes and communicates the organization's risk management priorities, constraints, and appetite; supports permitting, waivers, and risk-based gating.
- **ISO31000-2018** (ISO) -- ISO 31000:2018 -- Provides principles, framework, and process for managing risk; supports threat modeling, waiver governance, and risk-based architectural decision-making.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-03
- BSA-03

#### 5.2.2 Related Standard

GOV-01, GOV-02, GOV-04, GOV-11, SEC-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
