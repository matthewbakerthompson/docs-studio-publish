---
standard_id: VEND-12
title: "Vendor change notification expectations should exist for critical dependencies"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-04, SRD-03]
reference_ids: [ISO27002-2022-5.22, NIST800-53r5-SA-9, COBIT2019-APO10, ITIL4-SUPM]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Vendor change notification expectations exist for critical dependencies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-12.v1}}
## 1. Standard Statements

- Change notification expectations (material changes, outages, security events) must be defined for critical vendor services.
- Notification expectations must be documented in the vendor agreement and communicated to relationship owners.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical vendor dependencies are established, vendor agreements are negotiated or renewed, or change notification expectations are documented or updated.

This standard exists to operationalize the following architectural principles:

- BSA-04 — Align architecture to how the organization operates
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway agreement specifies 30-day notice for material changes, 72-hour notice for planned outages, and 24-hour notification for security events. The CRM contract includes similar clauses. Notification expectations are documented in the vendor register. Evidence includes vendor change notification expectations for critical dependencies.

**Non-Compliant Example:** A critical billing SaaS provided no advance notice of a major API change; the integration broke in production. Security incidents are not communicated in a defined timeframe. No change notification expectations exist in vendor agreements. The organization learns of vendor changes and outages only when services fail.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical vendor dependencies are established; vendor agreements are negotiated or renewed; or change notification expectations are documented or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Vendor change notification expectations exist for critical dependencies

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.22** (ISO) -- Control 5.22 (Monitoring review and change management of supplier services) -- Requires monitoring and change management of supplier services; supports ongoing vendor oversight standards.
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-04
- SRD-03

#### 5.2.2 Related Standard

OPS-11, GOV-08, VEND-03, VEND-05, VEND-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
