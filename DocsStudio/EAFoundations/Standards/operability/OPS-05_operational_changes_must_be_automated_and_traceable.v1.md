---
standard_id: OPS-05
title: "Operational changes must be automated and traceable"
domain: "Operability Reliability & Lifecycle"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-04, SRD-03]
reference_ids: [NIST800-53r5-SA-10, ISO27002-2022-8.9, COBIT2019-BAI06, COBIT2019-BAI10, ITIL4-CHG, ITIL4-REL, ISO20000-1-2018]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "CI/CD or change tracking exists; approvals recorded where required"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.ops-05.v1}}
## 1. Standard Statements

- Deployments and configuration changes must be traceable (e.g., change ticket, pipeline run); automation is preferred for critical services.
- Manual changes must be documented with justification and approver; records must be retained for audit.

## 2. Purpose

### 2.1 Understanding This Standard

Operability Reliability & Lifecycle standards establish expectations for how critical systems are operated, monitored, and supported.

Teams encounter this standard when new critical services are deployed, deployment or change procedures are established or modified, or manual changes are performed in production.

This standard exists to operationalize the following architectural principles:

- SRO-04 — Prefer automation over manual intervention
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The CRM application is deployed via a CI/CD pipeline; every commit is traceable to a deployment, and approvals are recorded in the change management tool. A rare manual change to a production database was documented with justification and approval reference. Evidence includes pipeline history, change tickets, and approval logs for the last 90 days.

**Non-Compliant Example:** A team deploys the billing service by manually copying files to servers and running scripts. No change tracking exists; when a deployment causes an outage, the team cannot determine which change introduced the defect. A manual hotfix was applied without documentation. Auditors find no evidence of traceable deployment or approval for production changes.

## 3. Applicability

This standard applies to Operability Reliability & Lifecycle assets and changes. Compliance is required when: new critical services are deployed; deployment or change procedures are established or modified; or manual changes are performed in production.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

CI/CD or change tracking exists; approvals recorded where required

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SA-10** (NIST) -- SA-10 Developer Configuration Management -- Requires configuration management across lifecycle phases (design through disposal) and tracking authorized changes.
- **ISO27002-2022-8.9** (ISO) -- Control 8.9 (Configuration management) -- Configuration management expectations; supports APP-04.
- **COBIT2019-BAI06** (COBIT) -- BAI06 Managed IT Changes -- Manages all IT changes in a controlled manner to minimize disruption; supports change enablement, versioning, and release governance.
- **COBIT2019-BAI10** (COBIT) -- BAI10 Managed Configuration -- Defines and maintains descriptions and relationships of IT resources; supports configuration management, baselines, and environment separation.
- **ITIL4-CHG** (ITIL) -- Change Enablement practice -- Maximizes successful service and product changes by managing risk, authorizing changes, and managing the change schedule; supports change governance and standards evaluation.
- **ITIL4-REL** (ITIL) -- Release Management practice -- Makes new and changed services and features available for use in a controlled manner; supports automated and traceable release procedures.
- **ISO20000-1-2018** (ISO) -- ISO/IEC 20000-1:2018 -- Requirements for an organization to establish, implement, maintain, and continually improve a service management system (SMS); supports service tiering, incident management, change procedures, and continuity.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-04
- SRD-03

#### 5.2.2 Related Standard

APP-05, GOV-08, GOV-09, OPS-11, PLAT-03

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
