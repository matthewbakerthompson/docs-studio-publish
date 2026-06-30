---
standard_id: OPS-02
title: "Critical systems must have monitoring alerting and log retention"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, SRD-03]
reference_ids: [NIST800-92, NIST800-53r5-AU-2, NIST800-53r5-AU-6, ISO27002-2022-8.15, ISO27002-2022-8.16, COBIT2019-DSS01, ITIL4-MEM, NISTCSF2-DE.CM, NISTCSF2-DE.AE, ISO20000-1-2018]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Evidence-based artifacts for monitoring/alerting/log retention"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-02.v1}}
## 1. Standard Statements

- Monitoring and alerting must be configured for critical systems; log retention must support audit and incident response.
- Alert thresholds and log retention periods must be documented and reviewed on a defined cadence.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical systems are deployed, existing critical systems are modified, monitoring or alerting configurations change, or log retention policies are established or updated.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API has alerting for error rate, latency, and availability; thresholds are defined and reviewed quarterly. Application and infrastructure logs are retained for 90 days in a centralized log store, with audit-relevant events retained for 1 year. Evidence includes dashboards, alert rule definitions, and retention policy documentation. A recent incident was detected within 5 minutes and resolved using log analysis.

**Non-Compliant Example:** A customer-facing CRM system has no alerting; a database connection pool exhaustion was discovered only when users reported errors. Logs are written locally and rotated after 7 days; a compliance audit cannot produce 90-day retention for security-relevant events. No documented alert thresholds or retention policy exist.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical systems are deployed; existing critical systems are modified; monitoring or alerting configurations change; or log retention policies are established or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence-based artifacts for monitoring/alerting/log retention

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
- **NISTCSF2-DE.AE** (NIST) -- DE.AE — Adverse Event Analysis -- Anomalies, indicators of compromise, and other potentially adverse events are analyzed to characterize the events and detect cybersecurity incidents; supports audit trail analysis.
- **ISO20000-1-2018** (ISO) -- ISO/IEC 20000-1:2018 -- Requirements for an organization to establish, implement, maintain, and continually improve a service management system (SMS); supports service tiering, incident management, change procedures, and continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- SRD-03

#### 5.2.2 Related Standard

APP-08, INT-06, OPS-03, OPS-07, SEC-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
