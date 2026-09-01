---
standard_id: VEND-01
title: "External services must be identified and owned"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03, SRD-03]
reference_ids: [NIST800-53r5-SA-9, NIST800-161r1, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC, NISTCSF2-ID.AM]
required_fields: [systems.provider, systems.owner_org_id]
evidence_types: [None]
verification_summary: "Presence checks; evidence-based for critical dependencies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-01.v1}}
## 1. Standard Statements

- External service dependencies must be recorded in the vendor catalog with owner assigned; records must be complete.
- Ownership must be discoverable and updated when vendor relationship or responsibility changes.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new external services are onboarded, existing vendor relationships are modified, or vendor catalog records are created or updated.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API depends on a payment gateway and a fraud detection service; both are registered in the vendor catalog with provider name and owner (Platform team). The CRM uses an external email delivery service; it is owned by the Marketing Technology team. A vendor outage alert is routed to the correct owner within minutes. Evidence includes the vendor catalog with presence checks for critical dependencies.

**Non-Compliant Example:** A billing system uses an external tax calculation service that is not in any catalog. When the vendor has a security incident, no one knows who owns the relationship or whether the system is affected. Multiple teams use the same SaaS without coordinated ownership. Auditors find 15 external dependencies with no documented owner.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new external services are onboarded; existing vendor relationships are modified; or vendor catalog records are created or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks; evidence-based for critical dependencies

### Required metadata fields

- `systems.provider`
- `systems.owner_org_id`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03
- SRD-03

#### 5.2.2 Related Standard

APP-06, INT-01, GOV-10, VEND-02, VEND-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
