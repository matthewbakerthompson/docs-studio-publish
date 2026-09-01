---
standard_id: OPS-08
title: "Capacity and performance expectations should be considered for critical systems"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-01]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO09, COBIT2019-DSS01, ITIL4-SLM]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Capacity assumptions documented for critical systems"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-08.v1}}
## 1. Standard Statements

- Expected growth and capacity/performance considerations must be documented for critical systems.
- Capacity thresholds must be monitored; capacity plans must be reviewed against projected growth on a defined cadence.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical systems are deployed, capacity assumptions are established or reviewed, or significant growth or load changes are anticipated.

This standard exists to operationalize the following architectural principles:

- SRO-01 — Design for sustainable scale

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer database documents expected growth (20% annually) and capacity assumptions (CPU, memory, storage). Monitoring tracks utilization against thresholds; a quarterly review identified that storage would reach 80% within 6 months, triggering a capacity expansion. Evidence includes capacity documentation and review notes.

**Non-Compliant Example:** A billing system has no capacity documentation. A surge during month-end processing causes database saturation and timeout errors. No capacity thresholds are monitored; growth projections are not considered. The system was sized for initial load and has not been reviewed in two years. Post-incident review identifies lack of capacity planning as a root cause.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical systems are deployed; capacity assumptions are established or reviewed; or significant growth or load changes are anticipated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Capacity assumptions documented for critical systems

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-APO09** (COBIT) -- APO09 Managed Service Level Management -- Ensures IT services and service levels meet current and future enterprise needs; supports SLO definition and service tiering.
- **COBIT2019-DSS01** (COBIT) -- DSS01 Managed Operations -- Coordinates and executes operational procedures to deliver IT services; supports monitoring, logging, capacity planning, and operational documentation.
- **ITIL4-SLM** (ITIL) -- Service Level Management practice -- Sets clear business-based targets for service performance and measures achievement; supports SLO definition, service tiering, and capacity expectations.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-01

#### 5.2.2 Related Standard

INT-10, OPS-01, OPS-04, OPS-07, PLAT-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
