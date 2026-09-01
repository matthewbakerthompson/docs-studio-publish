---
standard_id: VEND-04
title: "ICT supply chain risk should be managed for critical vendors"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, SRD-03]
reference_ids: [ISO27002-2022-5.21, NIST800-161r1, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Vendor risk tiering and controls applied"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-04.v1}}
## 1. Standard Statements

- ICT supply chain risk assessment must be performed for critical vendors; findings must be documented.
- Risk assessments must be reviewed when vendor relationships or criticality change; review must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical vendors are onboarded, vendor criticality or relationships change, or supply chain risk assessments are performed or updated.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway and CRM are tiered as critical; both underwent supply chain risk assessments covering software provenance, subprocessors, and security practices. The payment gateway provides SBOMs; the CRM vendor completed a security questionnaire. Assessments are reviewed annually and when criticality changes. Evidence includes vendor risk tiering and control application documentation.

**Non-Compliant Example:** A critical SaaS vendor was never assessed for supply chain risk; the vendor's upstream dependency was compromised in a supply chain attack. No risk tiering exists for vendors; no controls are applied based on criticality. Vendor relationships have changed without risk reassessment. Auditors find no evidence of ICT supply chain risk management for critical vendors.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical vendors are onboarded; vendor criticality or relationships change; or supply chain risk assessments are performed or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Vendor risk tiering and controls applied

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.21** (ISO) -- Control 5.21 (Managing information security in the ICT supply chain) -- Requires managing ICT supply chain security risks; supports vendor/supply chain standards.
- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- SRD-03

#### 5.2.2 Related Standard

VEND-02, VEND-06, VEND-07, SEC-05, SEC-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
