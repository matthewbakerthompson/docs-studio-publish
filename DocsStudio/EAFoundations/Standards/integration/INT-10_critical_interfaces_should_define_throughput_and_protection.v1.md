---
standard_id: INT-10
title: "Critical interfaces should define throughput and protection expectations"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-01, SRO-02]
reference_ids: [ISO42010-2022, COBIT2019-DSS01, NISTCSF2-PR.IR]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Critical interface performance expectations documented; protection approach described if needed"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-10.v1}}
## 1. Standard Statements

- Throughput and latency expectations must be documented for critical interfaces; protective controls (throttling, quotas) must be implemented where risk warrants.
- Rate limits and circuit-breaker thresholds must be documented, configured, and monitored; breaches must be alerted.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-01 — Design for sustainable scale
- SRO-02 — Expect failure and design for recovery

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway interface documents throughput (1000 req/s), latency (p99 < 200ms), and throttling (429 after 1000/min per client). Circuit-breaker thresholds are configured and monitored. A consumer spike triggers throttling rather than overwhelming the provider. SLOs are measurable.

**Non-Compliant Example:** A critical API has no documented throughput or protection. A consumer misconfiguration sends 10,000 req/s. The provider fails under load. The outage cascades. No throttling or circuit breaker existed to protect the system.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Critical interface performance expectations documented; protection approach described if needed

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-DSS01** (COBIT) -- DSS01 Managed Operations -- Coordinates and executes operational procedures to deliver IT services; supports monitoring, logging, capacity planning, and operational documentation.
- **NISTCSF2-PR.IR** (NIST) -- PR.IR — Technology Infrastructure Resilience -- Manages security architectures to protect asset confidentiality, integrity, and availability and organizational resilience; supports safe failure, recovery, and retry.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-01
- SRO-02

#### 5.2.2 Related Standard

INT-02, INT-05, INT-06, OPS-01, OPS-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
