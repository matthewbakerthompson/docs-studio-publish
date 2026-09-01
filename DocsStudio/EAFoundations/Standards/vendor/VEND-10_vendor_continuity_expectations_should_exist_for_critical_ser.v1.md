---
standard_id: VEND-10
title: "Vendor continuity expectations should exist for critical services"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02, SRD-03]
reference_ids: [NIST800-53r5-CP-2, NIST800-53r5-SA-9, COBIT2019-DSS04, COBIT2019-APO10, ITIL4-SUPM, ITIL4-SACM]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Continuity posture documented for critical vendor dependencies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-10.v1}}
## 1. Standard Statements

- Continuity expectations (BCP/DR posture) must be documented for critical vendor services; expectations must be in agreements.
- Continuity must be validated periodically through vendor attestation or testing; validation must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical vendor services are onboarded, continuity expectations are documented or updated, or vendor attestation or continuity testing is performed.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway and CRM vendors provide annual continuity attestations covering RTO, RPO, and DR testing. Continuity posture is documented in the vendor register. A tabletop exercise last year validated the payment gateway's failover procedure. Evidence includes continuity posture documentation for critical vendor dependencies.

**Non-Compliant Example:** A critical billing SaaS has no documented continuity expectations. When the vendor had a regional outage, the organization did not know the vendor's RTO or failover capabilities. No attestation or testing has been performed. Auditors find no evidence of vendor continuity expectations for critical services.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical vendor services are onboarded; continuity expectations are documented or updated; or vendor attestation or continuity testing is performed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Continuity posture documented for critical vendor dependencies

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-CP-2** (NIST) -- CP-2 Contingency Plan -- Requires contingency planning aligned to mission/business; supports DR/BCP standards.
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **COBIT2019-DSS04** (COBIT) -- DSS04 Managed Continuity -- Establishes and maintains a business continuity plan enabling timely recovery; supports backup/restore, DR testing, and vendor continuity expectations.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **ITIL4-SACM** (ITIL) -- Service Continuity Management practice -- Ensures service availability and performance are maintained at sufficient levels in the event of a disaster; supports DR, backup/restore, and vendor continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02
- SRD-03

#### 5.2.2 Related Standard

OPS-04, PLAT-05, VEND-03, VEND-05, VEND-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
