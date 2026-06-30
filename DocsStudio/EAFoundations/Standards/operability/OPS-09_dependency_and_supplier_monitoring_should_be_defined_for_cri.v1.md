---
standard_id: OPS-09
title: "Dependency and supplier monitoring should be defined for critical services"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, SRD-03]
reference_ids: [ISO27002-2022-5.22, NIST800-53r5-SA-9, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Dependency monitoring plan exists for critical services"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-09.v1}}
## 1. Standard Statements

- Monitoring expectations must be defined for key internal and external dependencies of critical services.
- Monitoring must include alerting for degraded or unavailable supplier services; coverage must be documented.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical services are deployed, dependencies or supplier integrations are added or changed, or dependency monitoring plans are established or updated.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The order-processing system depends on a payment gateway and an inventory API. Monitoring is defined for both: health checks, latency, error rate. Alerts fire when the payment gateway returns errors or is unreachable. A dependency monitoring plan documents coverage and escalation. When the payment gateway had a regional outage, the team was alerted within 2 minutes.

**Non-Compliant Example:** A CRM integrates with an external email service. No monitoring exists for the email service; when the provider has an outage, the CRM team is unaware until customers complain. Dependency monitoring is not defined; there is no alerting for degraded or unavailable supplier services. Incident response is delayed by hours.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical services are deployed; dependencies or supplier integrations are added or changed; or dependency monitoring plans are established or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Dependency monitoring plan exists for critical services

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.22** (ISO) -- Control 5.22 (Monitoring review and change management of supplier services) -- Requires monitoring and change management of supplier services; supports ongoing vendor oversight standards.
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- SRD-03

#### 5.2.2 Related Standard

APP-06, PLAT-02, VEND-03, VEND-08, OPS-02

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
