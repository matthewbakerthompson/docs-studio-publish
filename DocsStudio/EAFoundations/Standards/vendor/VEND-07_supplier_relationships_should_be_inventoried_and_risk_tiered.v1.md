---
standard_id: VEND-07
title: "Supplier relationships should be inventoried and risk-tiered"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRD-03, BSA-03]
reference_ids: [ISO27002-2022-5.19, NIST800-161r1, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Vendor inventory and risk tiering exist for critical suppliers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-07.v1}}
## 1. Standard Statements

- Supplier relationships must be inventoried and risk-tiered; tier must drive oversight requirements and be documented.
- Risk tiering must be reviewed on a defined cadence and updated when vendor criticality evolves; changes must be recorded.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new supplier relationships are established, vendor inventory is created or updated, or isk tiering is performed or revised.

This standard exists to operationalize the following architectural principles:

- SRD-03 — Make risk explicit and understandable
- BSA-03 — Make trade-offs explicit

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The vendor catalog includes 45 suppliers; 8 are tiered as critical (payment gateway, CRM, identity provider, etc.), 15 as high, 22 as standard. Critical vendors receive quarterly reviews; tiering was updated when the CRM began processing PII. Evidence includes vendor inventory and risk tiering for critical suppliers.

**Non-Compliant Example:** No centralized vendor inventory exists; individual teams track their own suppliers. A payment processor and a marketing email tool receive the same oversight. Vendor criticality has evolved (e.g., a vendor now processes regulated data) without tier updates. Auditors find no evidence of vendor inventory or risk tiering.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new supplier relationships are established; vendor inventory is created or updated; or risk tiering is performed or revised.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Vendor inventory and risk tiering exist for critical suppliers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.19** (ISO) -- Control 5.19 (Information security in supplier relationships) -- Requires managing information security risks in supplier relationships; supports vendor dependency standards.
- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-03
- BSA-03

#### 5.2.2 Related Standard

VEND-01, VEND-02, VEND-04, VEND-08, GOV-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
