---
standard_id: OPS-06
title: "Compliance verification should be continuous for critical assets"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-03, SRD-01]
reference_ids: [NIST800-53r5-CA-7, COBIT2019-MEA01, ITIL4-MEM, NISTCSF2-DE.CM]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Continuous monitoring signals exist or roadmap committed"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-06.v1}}
## 1. Standard Statements

- Critical assets must be subject to continuous or frequent compliance checks for high-impact controls.
- Compliance drift must be reported with assigned remediation owners and remediated within defined timelines.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when critical assets are designated, continuous compliance tooling is deployed, or compliance monitoring coverage is expanded or reviewed.

This standard exists to operationalize the following architectural principles:

- SRO-03 — Make operability a first-class concern
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API has continuous compliance checks: configuration drift detection runs hourly, and secrets management compliance is validated on each deployment. A drift alert detected an unauthorized firewall rule change; it was remediated within 4 hours. Evidence includes monitoring dashboards and a committed roadmap for expanding coverage to additional controls.

**Non-Compliant Example:** A critical system is assessed for compliance only during annual audits. Between audits, a developer disables MFA for a service account to automate a test; the change goes undetected for six months. Compliance drift is not monitored; remediation timelines are undefined. An audit finds the system non-compliant with no prior visibility.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: critical assets are designated; continuous compliance tooling is deployed; or compliance monitoring coverage is expanded or reviewed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Continuous monitoring signals exist or roadmap committed

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-CA-7** (NIST) -- CA-7 Continuous Monitoring -- Requires continuous monitoring strategy and ongoing assessment of controls; supports ongoing compliance verification.
- **COBIT2019-MEA01** (COBIT) -- MEA01 Managed Performance and Conformance Monitoring -- Monitors processes and services for conformance to performance standards; supports continuous compliance verification, evidence retention, and measurable standards.
- **ITIL4-MEM** (ITIL) -- Monitoring and Event Management practice -- Systematically observes services and service components, recording and reporting changes of state; supports monitoring, alerting, and continuous compliance.
- **NISTCSF2-DE.CM** (NIST) -- DE.CM — Continuous Monitoring -- Assets are monitored to find anomalies, indicators of compromise, and other potentially adverse events; supports monitoring, logging, scanning, and compliance verification.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-03
- SRD-01

#### 5.2.2 Related Standard

GOV-04, GOV-06, OPS-02, SEC-04, PLAT-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
