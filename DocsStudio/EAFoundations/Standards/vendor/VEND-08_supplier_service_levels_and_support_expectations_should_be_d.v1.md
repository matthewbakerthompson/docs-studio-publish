---
standard_id: VEND-08
title: "Supplier service levels and support expectations should be defined for critical dependencies"
domain: "Vendor & External Dependency"
togaf_domain: "Business Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, BSA-04]
reference_ids: [NIST800-53r5-SA-9, ISO27002-2022-5.22, COBIT2019-APO09, COBIT2019-APO10, ITIL4-SLM, ITIL4-SUPM, ISO20000-1-2018]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "SLA/support artifacts exist for critical vendor dependencies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-08.v1}}
## 1. Standard Statements

- Service levels, support expectations, and escalation paths must be defined for critical vendor dependencies; terms must be documented.
- Service level performance must be monitored and reported to relationship owners; breaches must be escalated with remediation.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical vendor dependencies are established, SLAs or support expectations are negotiated or updated, or performance is monitored or reported.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- BSA-04 — Align architecture to how the organization operates

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway has an SLA defining 99.9% availability, 4-hour support response for critical issues, and escalation path to vendor account management. Monthly performance reports are shared with the relationship owner. Evidence includes SLA/support artifacts for critical vendor dependencies.

**Non-Compliant Example:** A critical CRM has no SLA; when the vendor had a 6-hour outage, there was no defined escalation or remediation. Support expectations are informal. No performance monitoring or reporting exists. Relationship owners cannot articulate service level or support expectations for critical dependencies.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical vendor dependencies are established; SLAs or support expectations are negotiated or updated; or performance is monitored or reported.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

SLA/support artifacts exist for critical vendor dependencies

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **ISO27002-2022-5.22** (ISO) -- Control 5.22 (Monitoring review and change management of supplier services) -- Requires monitoring and change management of supplier services; supports ongoing vendor oversight standards.
- **COBIT2019-APO09** (COBIT) -- APO09 Managed Service Level Management -- Ensures IT services and service levels meet current and future enterprise needs; supports SLO definition and service tiering.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SLM** (ITIL) -- Service Level Management practice -- Sets clear business-based targets for service performance and measures achievement; supports SLO definition, service tiering, and capacity expectations.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **ISO20000-1-2018** (ISO) -- ISO/IEC 20000-1:2018 -- Requirements for an organization to establish, implement, maintain, and continually improve a service management system (SMS); supports service tiering, incident management, change procedures, and continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- BSA-04

#### 5.2.2 Related Standard

OPS-07, OPS-09, VEND-03, VEND-10, VEND-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
