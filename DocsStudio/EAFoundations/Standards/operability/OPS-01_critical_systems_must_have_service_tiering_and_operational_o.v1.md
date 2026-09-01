---
standard_id: OPS-01
title: "Critical systems must have service tiering and operational ownership"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-04, SRO-03]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-DSS01, COBIT2019-APO09, ITIL4-SLM, NISTCSF2-ID.AM, ISO20000-1-2018]
required_fields: [systems.service_tier, systems.owner_org_id, systems.criticality]
evidence_types: [None]
verification_summary: "Presence checks enforced for criticality threshold"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-01.v1}}
## 1. Standard Statements

- Service tier must be recorded in the systems catalog for critical systems; tier drives operational expectations.
- Operational ownership must be documented and discoverable; ownership must be updated when responsibilities change.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- BSA-04 — Align architecture to how the organization operates
- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The core payments platform is marked critical with service_tier "Tier 1" and owner_org_id pointing to the Payments Platform team. SLOs and escalation expectations are defined for the tier. When an outage occurs, the on-call rotation and response expectations are clear. Cost and effort align to business impact.

**Non-Compliant Example:** A system processing customer orders is critical to revenue but has no service tier or documented owner. Incidents are routed to a generic queue. No SLO exists. During a major outage, escalation takes hours because ownership is ambiguous. The system receives the same operational investment as non-critical workloads.

## 3. Applicability

This standard applies to critical systems and services that require defined service tiers and operational ownership. It applies when critical workloads are onboarded, service tiers are changed, or ownership records are updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks enforced for criticality threshold

### Required metadata fields

- `systems.service_tier`
- `systems.owner_org_id`
- `systems.criticality`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-DSS01** (COBIT) -- DSS01 Managed Operations -- Coordinates and executes operational procedures to deliver IT services; supports monitoring, logging, capacity planning, and operational documentation.
- **COBIT2019-APO09** (COBIT) -- APO09 Managed Service Level Management -- Ensures IT services and service levels meet current and future enterprise needs; supports SLO definition and service tiering.
- **ITIL4-SLM** (ITIL) -- Service Level Management practice -- Sets clear business-based targets for service performance and measures achievement; supports SLO definition, service tiering, and capacity expectations.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.
- **ISO20000-1-2018** (ISO) -- ISO/IEC 20000-1:2018 -- Requirements for an organization to establish, implement, maintain, and continually improve a service management system (SMS); supports service tiering, incident management, change procedures, and continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-04
- SRO-03

#### 5.2.2 Related Standard

APP-01, OPS-02, OPS-04, GOV-10, PLAT-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
