---
standard_id: OPS-10
title: "Post-incident reviews should be performed for high-impact incidents"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02, SRO-03]
reference_ids: [NIST800-53r5-IR-4, COBIT2019-DSS02, ITIL4-IM, ITIL4-PM, NISTCSF2-RS.MA]
required_fields: []
evidence_types: [Link]
verification_summary: "Post-incident review artifacts exist for high-impact incidents"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-10.v1}}
## 1. Standard Statements

- Post-incident reviews must be performed for high-impact incidents within a defined timeframe.
- Review findings must be documented with assigned owners; remediation must be tracked to closure.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when high-impact incidents occur, post-incident reviews are conducted, or emediation actions from reviews are tracked or closed.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A 4-hour payment API outage caused by a database connection pool exhaustion triggered a post-incident review. The review documented root cause, contributing factors, and 5 remediation actions: 3 completed (pool tuning, alerting), 2 in progress (runbook update, capacity review). The review artifact is stored in the incident register with closure tracking.

**Non-Compliant Example:** A billing system outage affecting 10,000 customers had no post-incident review. The same root cause (upstream API timeout without circuit breaker) recurred three months later. No remediation actions were documented or tracked. Incident response improved ad-hoc, but no formal learning or prevention measures were implemented.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: high-impact incidents occur; post-incident reviews are conducted; or remediation actions from reviews are tracked or closed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Post-incident review artifacts exist for high-impact incidents

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-IR-4** (NIST) -- IR-4 Incident Handling -- Requires incident handling capability for detection/analysis/containment/eradication/recovery; supports incident response readiness standards.
- **COBIT2019-DSS02** (COBIT) -- DSS02 Managed Service Requests and Incidents -- Provides timely and effective response to service requests and incidents; supports incident response readiness and post-incident review.
- **ITIL4-IM** (ITIL) -- Incident Management practice -- Minimizes negative impact of incidents by restoring normal service operation as quickly as possible; supports incident response readiness and escalation.
- **ITIL4-PM** (ITIL) -- Problem Management practice -- Reduces likelihood and impact of incidents by identifying root causes and managing workarounds; supports post-incident review expectations.
- **NISTCSF2-RS.MA** (NIST) -- RS.MA — Incident Management -- Incidents are managed from detection through resolution; supports incident response readiness, escalation, and post-incident review.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02
- SRO-03

#### 5.2.2 Related Standard

OPS-03, OPS-04, OPS-06, SEC-07, GOV-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
