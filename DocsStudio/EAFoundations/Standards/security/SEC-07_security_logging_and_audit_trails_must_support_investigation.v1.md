---
standard_id: SEC-07
title: "Security logging and audit trails must support investigation for critical assets"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-03, SRO-03]
reference_ids: [NIST800-53r5-AU-2, NIST800-53r5-AU-6, ISO27002-2022-8.15, ISO27002-2022-8.16, COBIT2019-DSS05, ITIL4-ISM, NISTCSF2-DE.CM, NISTCSF2-DE.AE]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Security logging coverage exists for critical tiers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-07.v1}}
## 1. Standard Statements

- Security-relevant logs and audit trails must be produced for critical assets; scope must support investigation and response.
- Audit trail integrity must be protected against tampering or deletion; retention must meet regulatory and operational requirements.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new critical assets are deployed, logging requirements are established or changed, or audit trail protection is implemented or reviewed.

This standard exists to operationalize the following architectural principles:

- SRD-03 — Make risk explicit and understandable
- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API logs authentication events, authorization decisions, and data access; logs are retained for 1 year and stored in a tamper-evident system. A recent security incident was investigated using these logs; the attacker's actions were fully reconstructed. Audit trail integrity is protected via access controls and checksums. Evidence includes logging coverage documentation for critical tiers.

**Non-Compliant Example:** A CRM handling PII has minimal logging; authentication failures are not logged. After a suspected breach, investigators cannot determine scope or timeline. Logs that existed were overwritten or deleted. No evidence of audit trail integrity protection. A compliance audit finds logging insufficient for investigation.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new critical assets are deployed; logging requirements are established or changed; or audit trail protection is implemented or reviewed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Security logging coverage exists for critical tiers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AU-2** (NIST) -- AU-2 Event Logging -- Defines requirements to identify/select events to log and review/update logging needs.
- **NIST800-53r5-AU-6** (NIST) -- AU-6 Audit Record Review Analysis and Reporting -- Requires regular review/analysis/reporting of audit records; supports monitoring/alerting expectations.
- **ISO27002-2022-8.15** (ISO) -- Control 8.15 (Logging) -- Logging expectations; supports APP-08.
- **ISO27002-2022-8.16** (ISO) -- Control 8.16 (Monitoring activities) -- Monitoring expectations; supports APP-08.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **NISTCSF2-DE.CM** (NIST) -- DE.CM — Continuous Monitoring -- Assets are monitored to find anomalies, indicators of compromise, and other potentially adverse events; supports monitoring, logging, scanning, and compliance verification.
- **NISTCSF2-DE.AE** (NIST) -- DE.AE — Adverse Event Analysis -- Anomalies, indicators of compromise, and other potentially adverse events are analyzed to characterize the events and detect cybersecurity incidents; supports audit trail analysis.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-03
- SRO-03

#### 5.2.2 Related Standard

APP-08, INT-06, OPS-02, OPS-03, GOV-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
