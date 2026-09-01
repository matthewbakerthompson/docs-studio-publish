---
standard_id: SEC-15
title: "Identity lifecycle events must be governed and traceable"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, SRD-03, BSA-04]
reference_ids: [NIST800-53r5-AC-2, NIST800-53r5-IA-4, ISO27002-2022-5.16, ISO27002-2022-5.18, COBIT2019-DSS05, ITIL4-ISM, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: [systems.identity_source, systems.joiner_mover_leaver_process, systems.deprovisioning_sla]
evidence_types: [Link, Attestation]
verification_summary: "Authoritative identity source and joiner/mover/leaver controls are documented and evidenced"
supported_by_patterns: PAT-007
---

# {{chunk:ea.title.standard.sec-15.v1}}
## 1. Standard Statements

- Workforce, contractor, service, and privileged identities must have an authoritative source, accountable owner, and lifecycle process covering creation, modification, suspension, and removal.
- Joiner, mover, leaver, and role-change events must trigger timely access updates; deprovisioning and high-risk access removal must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new systems are onboarded to enterprise identity services, identity sources change, access provisioning is automated or modified, service accounts are created, or workforce/contractor lifecycle processes affect system access.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- SRD-03 — Make risk explicit and understandable
- BSA-04 — Align architecture to how the organization operates

Teams can accelerate compliance by adopting approved patterns:

- PAT-007 — Identity & Access Management Pattern

### 2.2 Practical Examples

**Compliant Example:** A claims platform uses HR as the authoritative workforce identity source and the enterprise IdP for application access. New hires receive access through approved role mappings, transfers trigger access reevaluation, and terminations disable access within the defined SLA. Service accounts have named owners and expiration or review dates. Evidence includes IdP provisioning rules, deprovisioning logs, and lifecycle control attestations.

**Non-Compliant Example:** A business application maintains local user accounts independent of HR or enterprise identity. Team leads manually request access by email, transfers do not trigger review, and terminated contractors remain active for months. No owner is assigned for service accounts. An audit cannot prove that identity lifecycle events reliably remove access.

## 3. Applicability

This standard applies to systems, applications, platforms, SaaS services, service accounts, and privileged access paths that create, consume, or rely on enterprise identities. It applies when: new systems are onboarded; identity integration patterns are created or changed; provisioning or deprovisioning processes are modified; service accounts are created; or workforce and contractor access is reviewed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; compensating controls; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Authoritative identity source and joiner/mover/leaver controls are documented and evidenced.

### Required metadata fields

- `systems.identity_source`
- `systems.joiner_mover_leaver_process`
- `systems.deprovisioning_sla`

### Evidence expectations

- Identity source or IdP integration record
- Provisioning and deprovisioning workflow or policy link
- Sample lifecycle event evidence showing access update or removal
- Service account owner and review record, where applicable

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AC-2** (NIST) -- AC-2 Account Management -- Requires managing information system accounts across lifecycle events, including provisioning, modification, review, disabling, and removal.
- **NIST800-53r5-IA-4** (NIST) -- IA-4 Identifier Management -- Requires managing identifiers for users, groups, roles, and devices across their lifecycle.
- **ISO27002-2022-5.16** (ISO) -- Control 5.16 (Identity management) -- Identity management expectations supporting controlled access.
- **ISO27002-2022-5.18** (ISO) -- Control 5.18 (Access rights) -- Provision, review, modify, and remove access rights in accordance with access control policy.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity and access control.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity and access control.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- SRD-03
- BSA-04

#### 5.2.2 Related Standard

SEC-01, SEC-02, SEC-10, SEC-14, SEC-16, SEC-17, DATA-07, GOV-04

#### 5.2.3 Satisfied by Patterns

PAT-007

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
