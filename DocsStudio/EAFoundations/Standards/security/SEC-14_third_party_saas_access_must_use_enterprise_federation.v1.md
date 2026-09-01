---
standard_id: SEC-14
title: "Third-party SaaS access must use enterprise federation"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, SRD-01]
reference_ids: [ISO27002-2022-5.16, NIST800-53r5-IA-2, NIST800-53r5-AC-2, COBIT2019-DSS05, ITIL4-ISM, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: [systems.provider, interfaces.auth_method]
evidence_types: [Link, Attestation]
verification_summary: "For external SaaS access paths, evidence shows enterprise federation and MFA for privileged access"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-14.v1}}
## 1. Standard Statements

- Workforce access to third-party SaaS handling enterprise data must use enterprise federated identity through an approved IdP.
- Local SaaS-native accounts must be disabled or tightly controlled as exception-only break-glass access; privileged paths must enforce MFA and periodic review.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new third-party SaaS services are onboarded, identity integration patterns are changed, or privileged SaaS access paths are reviewed.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- PAT-006 — Vendor onboarding and risk assessment includes identity, access, and security posture checks for third-party services.

### 2.2 Practical Examples

**Compliant Example:** A CRM SaaS onboarding uses enterprise federation through Entra ID with SAML/OIDC SSO. Admin roles require MFA and are reviewed quarterly. Vendor-local admin credentials are disabled except one break-glass account stored in a central vault with monitored access and documented approval. Evidence includes IdP integration settings and privileged access review records.

**Non-Compliant Example:** A business unit adopts a SaaS analytics tool using local usernames/passwords with shared admin credentials. Offboarding relies on manual SaaS account cleanup and misses departed users. No federation configuration exists, MFA is optional, and there is no evidence of privileged access review. Audit identifies orphaned accounts and elevated unauthorized access risk.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new third-party SaaS services are onboarded; identity integration patterns are changed; or privileged SaaS access paths are reviewed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

For external SaaS access paths, evidence shows enterprise federation and MFA for privileged access

### Required metadata fields

- `systems.provider`
- `interfaces.auth_method`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.16** (ISO) -- Control 5.16 (Identity management) -- Identity management expectations supporting controlled access; supports DATA-07.
- **NIST800-53r5-IA-2** (NIST) -- IA-2 Identification and Authentication (Organizational Users) -- Specifies identification and authentication requirements for organizational users including mechanisms such as multi-factor authentication; supports MFA requirements for privileged access.
- **NIST800-53r5-AC-2** (NIST) -- AC-2 Account Management -- Requires managing information system accounts across lifecycle events, including provisioning and deprovisioning.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- SRD-01

#### 5.2.2 Related Standard

SEC-01, SEC-02, SEC-13, INT-03, VEND-02

#### 5.2.3 Satisfied by Patterns

PAT-006

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
