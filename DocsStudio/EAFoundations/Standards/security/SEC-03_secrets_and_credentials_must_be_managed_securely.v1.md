---
standard_id: SEC-03
title: "Secrets and credentials must be managed securely"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, SRO-04]
reference_ids: [NIST800-53r5-IA-5, ISO27002-2022-8.9, COBIT2019-DSS05, ITIL4-ISM, NISTCSF2-PR.AA]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Secrets management approach documented for critical tiers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-03.v1}}
## 1. Standard Statements

- Secrets must not be embedded in code or config; approved secrets management must be used.
- Credentials must be rotated per policy and protected in transit and at rest; access must be auditable.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new applications or integrations are deployed, credentials or API keys are provisioned, or secrets management approach is changed.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- SRO-04 — Prefer automation over manual intervention

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API retrieves database credentials from a centralized secrets manager at runtime; no secrets exist in source code or configuration files. Credentials are rotated quarterly. The secrets management approach is documented and attested for the critical tier. A recent code scan found no hardcoded secrets.

**Non-Compliant Example:** A CRM integration has API keys stored in a config file committed to the repository; the key was exposed when the repo was briefly public. Database credentials are shared via email for "convenience." No secrets manager is used. A security scan identifies 12 instances of potential secret exposure in the codebase.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new applications or integrations are deployed; credentials or API keys are provisioned; or secrets management approach is changed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Secrets management approach documented for critical tiers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-IA-5** (NIST) -- IA-5 Authenticator Management -- Defines requirements for managing authenticators (initialization
- **ISO27002-2022-8.9** (ISO) -- Control 8.9 (Configuration management) -- Configuration management expectations; supports APP-04.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- SRO-04

#### 5.2.2 Related Standard

APP-04, PLAT-03, SEC-01, SEC-10, PLAT-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
