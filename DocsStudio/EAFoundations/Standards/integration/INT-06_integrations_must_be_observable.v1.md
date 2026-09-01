---
standard_id: INT-06
title: "Integrations must be observable"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, SRO-02]
reference_ids: [NIST800-92, NIST800-53r5-AU-2, NIST800-53r5-AU-6, ISO27002-2022-8.15, ISO27002-2022-8.16, COBIT2019-DSS01, ITIL4-MEM, NISTCSF2-DE.CM]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Evidence links to dashboards/log stores/alert policies"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-06.v1}}
## 1. Standard Statements

- Logging and monitoring must be in place for all integrations; coverage must be documented.
- High-impact integrations must have alerting configured; alert thresholds must be defined and reviewed.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- SRO-02 — Expect failure and design for recovery

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway integration has a monitoring dashboard showing latency, error rate, and throughput. Alerts fire when error rate exceeds 1%. Logs are centralized. An outage is detected within minutes; the team traces the failure to a timeout configuration change.

**Non-Compliant Example:** A critical integration has no logging or monitoring. It fails silently for two hours. Customers report missing data. The team discovers the failure only when support escalates. Root cause analysis is impossible because no logs exist.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence links to dashboards/log stores/alert policies

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-92** (NIST) -- NIST SP 800-92 -- Guidance for establishing and operating log management programs; supports logging/monitoring evidence requirements.
- **NIST800-53r5-AU-2** (NIST) -- AU-2 Event Logging -- Defines requirements to identify/select events to log and review/update logging needs.
- **NIST800-53r5-AU-6** (NIST) -- AU-6 Audit Record Review Analysis and Reporting -- Requires regular review/analysis/reporting of audit records; supports monitoring/alerting expectations.
- **ISO27002-2022-8.15** (ISO) -- Control 8.15 (Logging) -- Logging expectations; supports APP-08.
- **ISO27002-2022-8.16** (ISO) -- Control 8.16 (Monitoring activities) -- Monitoring expectations; supports APP-08.
- **COBIT2019-DSS01** (COBIT) -- DSS01 Managed Operations -- Coordinates and executes operational procedures to deliver IT services; supports monitoring, logging, capacity planning, and operational documentation.
- **ITIL4-MEM** (ITIL) -- Monitoring and Event Management practice -- Systematically observes services and service components, recording and reporting changes of state; supports monitoring, alerting, and continuous compliance.
- **NISTCSF2-DE.CM** (NIST) -- DE.CM — Continuous Monitoring -- Assets are monitored to find anomalies, indicators of compromise, and other potentially adverse events; supports monitoring, logging, scanning, and compliance verification.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- SRO-02

#### 5.2.2 Related Standard

APP-08, INT-05, OPS-02, OPS-03, SEC-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
