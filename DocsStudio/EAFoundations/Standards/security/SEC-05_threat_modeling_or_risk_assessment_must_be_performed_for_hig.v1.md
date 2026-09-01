---
standard_id: SEC-05
title: "Threat modeling or risk assessment must be performed for high-impact changes"
domain: "Security & Risk Architecture"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-03, BSA-03]
reference_ids: [NIST800-53r5-RA-3, COBIT2019-APO12, ITIL4-ISM, ITIL4-RM, NISTCSF2-ID.RA, ISO31000-2018]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Risk assessment artifact exists for high-risk changes"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-05.v1}}
## 1. Standard Statements

- Risk assessment (and threat model where appropriate) must be performed for high-impact changes; output must be documented.
- Assessment findings must be linked to remediation actions; remediation must be tracked to closure before release.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new high-impact applications or features are introduced, significant architectural changes are proposed, or new sensitive data flows are created.

This standard exists to operationalize the following architectural principles:

- SRD-03 — Make risk explicit and understandable
- BSA-03 — Make trade-offs explicit

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A new payment API handling cardholder data underwent a threat model before design finalization. The assessment identified 8 threats; 6 were mitigated in design, 2 documented as accepted risks with compensating controls. The artifact is linked to the change request and remediation actions are tracked. A similar assessment was performed for a major CRM upgrade handling PII.

**Non-Compliant Example:** A new customer data export feature was deployed without threat modeling. The feature allowed bulk export without rate limiting; it was abused for data exfiltration. No risk assessment was performed. A post-breach review found that threat modeling would have identified the risk. No assessment artifacts exist for high-impact changes in the last 12 months.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new high-impact applications or features are introduced; significant architectural changes are proposed; or new sensitive data flows are created.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Risk assessment artifact exists for high-risk changes

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-RA-3** (NIST) -- RA-3 Risk Assessment -- Requires periodic risk assessments considering threats/vulnerabilities and updating for significant changes; supports threat modeling/risk review standards.
- **COBIT2019-APO12** (COBIT) -- APO12 Managed Risk -- Identifies, assesses, and reduces IT-related risk within tolerance levels; supports threat modeling, vulnerability management, and waiver governance.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **ITIL4-RM** (ITIL) -- Risk Management practice -- Ensures the organization understands and effectively handles risk; supports threat modeling, vulnerability management, and risk-based decision-making.
- **NISTCSF2-ID.RA** (NIST) -- ID.RA — Risk Assessment -- Understands cybersecurity risk to the organization, assets, and individuals; supports threat modeling, vulnerability management, and remediation SLAs.
- **ISO31000-2018** (ISO) -- ISO 31000:2018 -- Provides principles, framework, and process for managing risk; supports threat modeling, waiver governance, and risk-based architectural decision-making.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-03
- BSA-03

#### 5.2.2 Related Standard

APP-05, INT-13, INT-14, SEC-08, VEND-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
