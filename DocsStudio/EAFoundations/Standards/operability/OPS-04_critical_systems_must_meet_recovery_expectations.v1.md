---
standard_id: OPS-04
title: "Critical systems must meet recovery expectations"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02, SRO-01]
reference_ids: [NIST800-53r5-CP-2, NIST800-53r5-CP-4, ISO27002-2022-8.13, COBIT2019-DSS04, ITIL4-SACM, NISTCSF2-RC.RP, NISTCSF2-PR.IR, ISO20000-1-2018]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "DR plan exists; tests performed at defined cadence for critical tiers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-04.v1}}
## 1. Standard Statements

- Recovery objectives (RTO/RPO) must be documented for critical systems; procedures must be documented.
- Recovery procedures must be tested on a defined cadence; test results must evidence meeting objectives.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical systems are deployed, ecovery expectations are defined or changed, DR plans are created or updated, or ecovery tests are scheduled or performed.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- SRO-01 — Design for sustainable scale

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer database has defined RTO of 4 hours and RPO of 1 hour. A DR plan exists and is tested semi-annually; the last test (2024-02-15) validated recovery to the standby site within 3.5 hours. Test results are documented and gaps (e.g., DNS failover timing) were remediated. Evidence includes the DR plan and test completion records.

**Non-Compliant Example:** A payment gateway has no documented recovery expectations. A DR test has not been run in three years. When a regional outage occurs, the team discovers that the backup restore procedure is outdated and fails; recovery takes 18 hours instead of the expected 4. Business continuity commitments are breached. No evidence of recovery testing exists.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical systems are deployed; recovery expectations are defined or changed; DR plans are created or updated; or recovery tests are scheduled or performed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

DR plan exists; tests performed at defined cadence for critical tiers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-CP-2** (NIST) -- CP-2 Contingency Plan -- Requires contingency planning aligned to mission/business; supports DR/BCP standards.
- **NIST800-53r5-CP-4** (NIST) -- CP-4 Contingency Plan Testing -- Requires testing/exercising contingency plans; supports DR testing evidence.
- **ISO27002-2022-8.13** (ISO) -- Control 8.13 (Information backup) -- Backup expectations to support availability and recovery; supports backup/restore standards.
- **COBIT2019-DSS04** (COBIT) -- DSS04 Managed Continuity -- Establishes and maintains a business continuity plan enabling timely recovery; supports backup/restore, DR testing, and vendor continuity expectations.
- **ITIL4-SACM** (ITIL) -- Service Continuity Management practice -- Ensures service availability and performance are maintained at sufficient levels in the event of a disaster; supports DR, backup/restore, and vendor continuity.
- **NISTCSF2-RC.RP** (NIST) -- RC.RP — Incident Recovery Plan Execution -- Restoration activities are performed to ensure operational availability; supports recovery expectations, backup/restore, and DR testing.
- **NISTCSF2-PR.IR** (NIST) -- PR.IR — Technology Infrastructure Resilience -- Manages security architectures to protect asset confidentiality, integrity, and availability and organizational resilience; supports safe failure, recovery, and retry.
- **ISO20000-1-2018** (ISO) -- ISO/IEC 20000-1:2018 -- Requirements for an organization to establish, implement, maintain, and continually improve a service management system (SMS); supports service tiering, incident management, change procedures, and continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02
- SRO-01

#### 5.2.2 Related Standard

OPS-01, OPS-03, OPS-12, PLAT-05, VEND-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
