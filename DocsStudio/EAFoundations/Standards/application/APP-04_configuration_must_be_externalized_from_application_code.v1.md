---
standard_id: APP-04
title: "Configuration must be externalized from application code"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRD-01, SRO-04]
reference_ids: [NIST800-53r5-CM-6, NIST800-53r5-IA-5, ISO27002-2022-8.9, COBIT2019-BAI10, ITIL4-SCM, NISTCSF2-PR.PS]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Require documented config/secrets management approach"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-04.v1}}
## 1. Standard Statements

- Configuration sources (environment, secrets manager, config service) must be documented and exclude hardcoded values.
- Sensitive configuration must use approved secrets management; access and rotation must be auditable.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when new applications are built, existing applications are refactored, or secrets or environment-specific settings are introduced.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- SRO-04 — Prefer automation over manual intervention

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment service reads database URLs, feature flags, and API keys from environment variables and a central secrets manager. Deploying to staging requires no code changes—only configuration updates. Credentials are rotated without redeployment. Different environments use different config sources with appropriate access controls.

**Non-Compliant Example:** Connection strings and API keys are embedded in source code. A developer accidentally commits credentials; they appear in version history. Promoting to production requires a code change. Rotating a compromised key requires a full release cycle.

## 3. Applicability

This standard applies to all applications that use configuration or credentials. It applies when: new applications are built; existing applications are refactored; or secrets or environment-specific settings are introduced. Compliance is assessed during architecture review and permitting.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require documented config/secrets management approach

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-CM-6** (NIST) -- CM-6 Configuration Settings -- Requires establishing/documenting/implementing secure configuration settings and managing deviations.
- **NIST800-53r5-IA-5** (NIST) -- IA-5 Authenticator Management -- Defines requirements for managing authenticators (initialization
- **ISO27002-2022-8.9** (ISO) -- Control 8.9 (Configuration management) -- Configuration management expectations; supports APP-04.
- **COBIT2019-BAI10** (COBIT) -- BAI10 Managed Configuration -- Defines and maintains descriptions and relationships of IT resources; supports configuration management, baselines, and environment separation.
- **ITIL4-SCM** (ITIL) -- Service Configuration Management practice -- Ensures accurate and reliable information about configuration items and their relationships is available; supports configuration baselines and CMDB.
- **NISTCSF2-PR.PS** (NIST) -- PR.PS — Platform Security -- Manages hardware, software, and services of physical and virtual platforms consistent with risk strategy; supports configuration, baselines, segmentation, and key management.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- SRO-04

#### 5.2.2 Related Standard

APP-05, APP-07, SEC-03, SEC-10, PLAT-03

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
