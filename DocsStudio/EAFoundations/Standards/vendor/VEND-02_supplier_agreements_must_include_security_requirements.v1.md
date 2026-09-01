---
standard_id: VEND-02
title: "Supplier agreements must include security requirements"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, BSA-01]
reference_ids: [ISO27002-2022-5.20, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC, ISO27001-2022]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Contract/security addendum reference exists for critical suppliers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-02.v1}}
## 1. Standard Statements

- Supplier agreements must include information security requirements commensurate with risk; requirements must be documented.
- Security requirements must be reviewed when agreements are renewed or materially changed; review must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new supplier agreements are negotiated, agreements are renewed or materially changed, or security addenda are added or updated.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- BSA-01 — Architecture decisions should support business outcomes

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway contract includes a security addendum covering encryption, access control, incident notification, and audit rights. The CRM SaaS agreement specifies data handling, subprocessor disclosure, and breach notification timelines. Security requirements were reviewed and updated at the last renewal. Evidence includes contract or addendum references for critical suppliers.

**Non-Compliant Example:** A customer data processing vendor was contracted without security requirements; the vendor experienced a breach and had no obligation to notify within a defined timeframe. No security addendum exists for critical suppliers. Contract renewals do not include security review. Auditors find no evidence of security requirements in supplier agreements.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new supplier agreements are negotiated; agreements are renewed or materially changed; or security addenda are added or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Contract/security addendum reference exists for critical suppliers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.20** (ISO) -- Control 5.20 (Addressing information security within supplier agreements) -- Requires embedding security requirements in supplier agreements; supports vendor contract standards.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- BSA-01

#### 5.2.2 Related Standard

SEC-01, SEC-14, VEND-01, VEND-04, VEND-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
