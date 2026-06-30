---
standard_id: VEND-03
title: "Supplier services must be monitored and change-managed"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, SRD-03]
reference_ids: [ISO27002-2022-5.22, NIST800-53r5-SA-9, COBIT2019-APO10, ITIL4-SUPM]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Monitoring/review cadence defined for critical suppliers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-03.v1}}
## 1. Standard Statements

- Supplier services must be monitored per criticality; monitoring scope and cadence must be documented.
- Vendor-initiated changes must be assessed for impact before acceptance; assessment and approval must be recorded.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical supplier relationships are established, monitoring or review cadence is defined or changed, or vendor-initiated changes are assessed or accepted.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway is monitored for availability and latency; a quarterly review assesses service health and upcoming changes. When the vendor announced an API version deprecation, the team assessed impact, planned migration, and documented the change in the vendor register. Evidence includes monitoring/review cadence documentation for critical suppliers.

**Non-Compliant Example:** A CRM depends on an external email service with no monitoring; a vendor outage was discovered only when customers complained. The vendor pushed a breaking API change with 30 days' notice; the integration failed in production. No change assessment process exists for vendor-initiated changes. Critical suppliers have no defined monitoring or review cadence.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical supplier relationships are established; monitoring or review cadence is defined or changed; or vendor-initiated changes are assessed or accepted.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Monitoring/review cadence defined for critical suppliers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.22** (ISO) -- Control 5.22 (Monitoring review and change management of supplier services) -- Requires monitoring and change management of supplier services; supports ongoing vendor oversight standards.
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- SRD-03

#### 5.2.2 Related Standard

OPS-02, OPS-09, VEND-08, VEND-10, VEND-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
