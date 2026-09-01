---
standard_id: PLAT-05
title: "Backup and restore must be implemented for critical tiers"
domain: "Platform Infrastructure & Hosting"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02, DEA-04]
reference_ids: [ISO27002-2022-8.13, NIST800-53r5-CP-2, COBIT2019-DSS04, ITIL4-SACM, NISTCSF2-RC.RP, NISTCSF2-PR.IR]
required_fields: []
evidence_types: [Link, ReferenceId]
verification_summary: "Backup policy + restore testing evidence exists"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.plat-05.v1}}
## 1. Standard Statements

- Backup and restore must be implemented for critical tiers; procedures must align with documented recovery expectations.
- Restore procedures must be tested on a defined cadence; test results must evidence recovery capability.

## 2. Purpose

### 2.1 Understanding This Standard

Platform Infrastructure & Hosting standards establish expectations for hosting, configuration, and platform dependencies.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- DEA-04 — Design for responsible data use over time

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payments database has a backup policy with RPO/RTO. Restore is tested quarterly; the last test completed successfully. Evidence of the test is retained. When corruption occurs, the team restores from backup with confidence. Recovery meets documented expectations.

**Non-Compliant Example:** Backups run but have never been tested. A ransomware event requires restore. The backup is corrupted or incomplete. Recovery takes days instead of hours. The organization learns too late that the backup strategy was inadequate.

## 3. Applicability

This standard applies to critical-tier systems and their supporting data stores. It applies when backup policies are defined, recovery processes are tested, or recovery objectives change.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Backup policy + restore testing evidence exists

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-8.13** (ISO) -- Control 8.13 (Information backup) -- Backup expectations to support availability and recovery; supports backup/restore standards.
- **NIST800-53r5-CP-2** (NIST) -- CP-2 Contingency Plan -- Requires contingency planning aligned to mission/business; supports DR/BCP standards.
- **COBIT2019-DSS04** (COBIT) -- DSS04 Managed Continuity -- Establishes and maintains a business continuity plan enabling timely recovery; supports backup/restore, DR testing, and vendor continuity expectations.
- **ITIL4-SACM** (ITIL) -- Service Continuity Management practice -- Ensures service availability and performance are maintained at sufficient levels in the event of a disaster; supports DR, backup/restore, and vendor continuity.
- **NISTCSF2-RC.RP** (NIST) -- RC.RP — Incident Recovery Plan Execution -- Restoration activities are performed to ensure operational availability; supports recovery expectations, backup/restore, and DR testing.
- **NISTCSF2-PR.IR** (NIST) -- PR.IR — Technology Infrastructure Resilience -- Manages security architectures to protect asset confidentiality, integrity, and availability and organizational resilience; supports safe failure, recovery, and retry.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02
- DEA-04

#### 5.2.2 Related Standard

OPS-01, OPS-04, OPS-12, PLAT-07, VEND-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
