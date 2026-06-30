---
standard_id: SEC-17
title: "Privileged access must use approved PAM and break-glass controls"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, SRD-03, SRO-03]
reference_ids: [NIST800-53r5-AC-2, NIST800-53r5-AC-6, NIST800-53r5-IA-2, NIST800-53r5-AU-2, ISO27002-2022-5.18, ISO27002-2022-8.2, COBIT2019-DSS05, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: [systems.privileged_access_model, systems.break_glass_process, systems.pam_evidence]
evidence_types: [Link, Attestation]
verification_summary: "Privileged access uses approved PAM or documented break-glass controls with MFA, logging, and review evidence"
supported_by_patterns: PAT-007
---

# {{chunk:ea.title.standard.sec-17.v1}}
## 1. Standard Statements

- Privileged access to critical systems, production environments, security tools, regulated data stores, and identity platforms must use an approved PAM capability or documented equivalent control.
- Break-glass access must be exceptional, time-bound, strongly authenticated, logged, reviewed after use, and periodically tested.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when privileged roles are created, production administration is designed, privileged access tooling is onboarded or changed, emergency access is requested, or privileged access evidence is reviewed.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- SRD-03 — Make risk explicit and understandable
- SRO-03 — Make operability a first-class concern

Teams can accelerate compliance by adopting approved patterns:

- PAT-007 — Identity & Access Management Pattern

### 2.2 Practical Examples

**Compliant Example:** Production database administration requires just-in-time elevation through the approved PAM platform, MFA, approval workflow, and session logging. Standing admin access is prohibited except for two break-glass accounts held in a central vault. Break-glass use triggers an alert, requires post-use review, and is tested quarterly. Evidence includes PAM policy configuration, access request history, and session log references.

**Non-Compliant Example:** Several engineers share a standing production administrator account with a static password. The password is stored in a team document, MFA is not enforced, and no one reviews sessions or commands. A production incident requires emergency access, but no break-glass procedure exists. After a suspicious change, investigators cannot determine who acted.

## 3. Applicability

This standard applies to privileged access for critical systems, production environments, administrative consoles, security tooling, identity platforms, cloud control planes, regulated data stores, and break-glass accounts. It applies when: privileged access paths are created or changed; PAM tooling is implemented or modified; emergency access is requested; privileged access is reviewed; or privileged access evidence is requested.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; compensating controls; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Privileged access uses approved PAM or documented break-glass controls with MFA, logging, and review evidence.

### Required metadata fields

- `systems.privileged_access_model`
- `systems.break_glass_process`
- `systems.pam_evidence`

### Evidence expectations

- PAM configuration or approved equivalent control record
- Privileged access request and approval evidence
- MFA enforcement evidence for privileged access paths
- Session, command, or activity log reference where supported
- Break-glass test and post-use review evidence

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AC-2** (NIST) -- AC-2 Account Management -- Requires managing privileged accounts, account conditions, review, disabling, and removal.
- **NIST800-53r5-AC-6** (NIST) -- AC-6 Least Privilege -- Requires limiting privileged functions and access to authorized users.
- **NIST800-53r5-IA-2** (NIST) -- IA-2 Identification and Authentication (Organizational Users) -- Specifies identification and authentication requirements including multi-factor authentication.
- **NIST800-53r5-AU-2** (NIST) -- AU-2 Event Logging -- Defines requirements to identify and log events needed for monitoring and investigation.
- **ISO27002-2022-5.18** (ISO) -- Control 5.18 (Access rights) -- Provision, review, modify, and remove access rights in accordance with access control policy.
- **ISO27002-2022-8.2** (ISO) -- Control 8.2 (Privileged access rights) -- Restricts and manages privileged access rights.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- SRD-03
- SRO-03

#### 5.2.2 Related Standard

SEC-02, SEC-07, SEC-10, SEC-13, SEC-15, SEC-16, PLAT-10, GOV-04

#### 5.2.3 Satisfied by Patterns

PAT-007

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
