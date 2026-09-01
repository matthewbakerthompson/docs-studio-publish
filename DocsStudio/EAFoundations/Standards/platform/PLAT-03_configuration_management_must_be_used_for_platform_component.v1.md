---
standard_id: PLAT-03
title: "Configuration management must be used for platform components"
domain: "Platform Infrastructure & Hosting"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-04, SRD-01]
reference_ids: [ISO27002-2022-8.9, NIST800-53r5-CM-6, COBIT2019-BAI10, ITIL4-SCM, NISTCSF2-PR.PS]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "IaC/config management approach exists"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.plat-03.v1}}
## 1. Standard Statements

- Configuration must be managed via configuration management (IaC, config service); drift must be detectable and remediable.
- Configuration changes must be traceable and auditable; change history must be retained per retention policy.

## 2. Purpose

### 2.1 Understanding This Standard

Platform Infrastructure & Hosting standards establish expectations for hosting, configuration, and platform dependencies.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-04 — Prefer automation over manual intervention
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** Platform components are provisioned via Terraform; configuration is in version control. Drift detection runs weekly. A change is traced to a commit and author. Deployment to a new environment is reproducible. Evidence of the approach is available for audit.

**Non-Compliant Example:** Servers are configured manually. Two environments diverge; a bug appears in production but not staging. A security setting is changed ad hoc and not documented. An audit cannot verify configuration state or change history.

## 3. Applicability

This standard applies to platform components across production and non-production environments. It applies when configuration is created, updated, promoted, or audited.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

IaC/config management approach exists

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-8.9** (ISO) -- Control 8.9 (Configuration management) -- Configuration management expectations; supports APP-04.
- **NIST800-53r5-CM-6** (NIST) -- CM-6 Configuration Settings -- Requires establishing/documenting/implementing secure configuration settings and managing deviations.
- **COBIT2019-BAI10** (COBIT) -- BAI10 Managed Configuration -- Defines and maintains descriptions and relationships of IT resources; supports configuration management, baselines, and environment separation.
- **ITIL4-SCM** (ITIL) -- Service Configuration Management practice -- Ensures accurate and reliable information about configuration items and their relationships is available; supports configuration baselines and CMDB.
- **NISTCSF2-PR.PS** (NIST) -- PR.PS — Platform Security -- Manages hardware, software, and services of physical and virtual platforms consistent with risk strategy; supports configuration, baselines, segmentation, and key management.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-04
- SRD-01

#### 5.2.2 Related Standard

APP-04, APP-05, OPS-05, OPS-11, PLAT-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
