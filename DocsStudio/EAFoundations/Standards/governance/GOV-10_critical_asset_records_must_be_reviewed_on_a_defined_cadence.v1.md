---
standard_id: GOV-10
title: "Critical asset records must be reviewed on a defined cadence"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [DEA-02, SRO-03]
reference_ids: [NIST800-53r5-CA-7, COBIT2019-MEA01, COBIT2019-APO12, ITIL4-RM, NISTCSF2-ID.AM]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Review timestamps and completion metrics exist for critical assets"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-10.v1}}
## 1. Standard Statements

- Critical asset records must be reviewed on a defined cadence; review completion must be evidenced.
- Review outcomes must be documented; identified gaps must have assigned remediation owners and target dates.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when critical assets are designated or re-tiered, eview cadences are established or changed, or asset metadata records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-02 — Ensure data is understandable, discoverable, and traceable
- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer database is a Tier 1 critical asset with a quarterly review cadence. The last review (2024-03-01) confirmed ownership, updated the dependency list, and identified a gap: the backup retention period was not documented. A remediation owner was assigned and the gap was closed within 30 days. Review timestamps and completion metrics are stored in the asset catalog.

**Non-Compliant Example:** The payment gateway is a critical asset but has not been reviewed in 18 months. The ownership field still lists a departed employee. A dependency on a deprecated authentication service was never updated. During an incident, responders waste time identifying the correct owner and dependencies. An audit finds no evidence of review cadence or completion for critical assets.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: critical assets are designated or re-tiered; review cadences are established or changed; or asset metadata records are updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Review timestamps and completion metrics exist for critical assets

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-CA-7** (NIST) -- CA-7 Continuous Monitoring -- Requires continuous monitoring strategy and ongoing assessment of controls; supports ongoing compliance verification.
- **COBIT2019-MEA01** (COBIT) -- MEA01 Managed Performance and Conformance Monitoring -- Monitors processes and services for conformance to performance standards; supports continuous compliance verification, evidence retention, and measurable standards.
- **COBIT2019-APO12** (COBIT) -- APO12 Managed Risk -- Identifies, assesses, and reduces IT-related risk within tolerance levels; supports threat modeling, vulnerability management, and waiver governance.
- **ITIL4-RM** (ITIL) -- Risk Management practice -- Ensures the organization understands and effectively handles risk; supports threat modeling, vulnerability management, and risk-based decision-making.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- SRO-03

#### 5.2.2 Related Standard

APP-01, APP-09, DATA-01, GOV-04, GOV-06

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
