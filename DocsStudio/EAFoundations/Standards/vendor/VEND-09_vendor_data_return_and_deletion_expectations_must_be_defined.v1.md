---
standard_id: VEND-09
title: "Vendor data return and deletion expectations must be defined for regulated data"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [DEA-04, SRD-01]
reference_ids: [ISO27002-2022-8.10, ISO15489-1-2016, COBIT2019-APO10, ITIL4-SUPM, DMBOK2-DS, NISTCSF2-PR.DS]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Contractual language or controls exist for return/deletion"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-09.v1}}
## 1. Standard Statements

- Data return and deletion expectations must be documented for vendors storing or processing regulated data; expectations must be verifiable.
- Data handling expectations must be verified during contract exit or renewal; verification must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new vendors are contracted to store or process regulated data, contracts are renewed or terminated, or data return/deletion expectations are established or verified.

This standard exists to operationalize the following architectural principles:

- DEA-04 — Design for responsible data use over time
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The CRM vendor contract specifies data return in standard format within 30 days of termination and deletion within 90 days, with attestation. The payment gateway contract includes similar clauses for transaction data. Data handling expectations were verified during the last renewal. Evidence includes contractual language or controls for return/deletion.

**Non-Compliant Example:** A customer data processing vendor has no contractual language for data return or deletion. When the contract was terminated, the organization could not obtain assurance that data was deleted. No verification occurs at renewal or exit. A compliance audit finds no defined or verifiable data return/deletion expectations for vendors handling regulated data.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new vendors are contracted to store or process regulated data; contracts are renewed or terminated; or data return/deletion expectations are established or verified.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Contractual language or controls exist for return/deletion

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-8.10** (ISO) -- Control 8.10 (Information deletion) -- Deletion/disposal expectations; supports DATA-08 and APP-09.
- **ISO15489-1-2016** (ISO) -- ISO 15489-1:2016 -- Records management principles covering retention/disposition responsibilities; supports DATA-08.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **DMBOK2-DS** (DAMA) -- Ch. 7 — Data Security -- Defines practices for ensuring data privacy and confidentiality, controlling access, and preventing unauthorized disclosure; supports classification, access control, and retention.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-04
- SRD-01

#### 5.2.2 Related Standard

DATA-02, DATA-08, SEC-11, VEND-02, VEND-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
