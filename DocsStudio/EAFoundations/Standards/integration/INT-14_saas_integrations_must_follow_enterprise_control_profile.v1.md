---
standard_id: INT-14
title: "SaaS integrations must follow the enterprise control profile"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Draft
version: v1.0
owner: InfoSec
derived_principles: [SRC-03, SRD-01, SRD-03, SRO-02]
reference_ids: [TOGAF10-EA-GOV, NIST800-53r5-SA-9, NIST800-53r5-SC-7, NIST800-53r5-SC-8, NIST800-53r5-IA-2, ISO27002-2022-5.15, ISO27002-2022-5.22, COBIT2019-APO10, COBIT2019-APO13, NISTCSF2-PR.AA, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: [systems.provider, interfaces.from_system, interfaces.to_system, interfaces.protocol, interfaces.direction, interfaces.auth_method, interfaces.data_classification]
evidence_types: [Link, Attestation, ReferenceId]
verification_summary: "SaaS integrations declare trust boundary controls, identity controls, and operational controls appropriate to risk tier"
supported_by_patterns: "PAT-001;PAT-006"
---

# {{chunk:ea.title.standard.int-14.v1}}
## 1. Standard Statements

- Integrations to third-party SaaS services must implement the enterprise SaaS integration control profile, including identity, trust-boundary, data protection, and operational resilience controls proportionate to risk.
- SaaS integration designs must document control selection, evidence references, and exceptions before production use; unmanaged or undocumented external integration paths are not permitted.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when a new SaaS integration is proposed, an existing SaaS integration changes materially, or a third-party integration control profile is updated.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise
- SRD-01 — Address security and risk early
- SRD-03 — Make risk explicit and understandable
- SRO-02 — Expect failure and design for recovery

Teams can accelerate compliance by adopting approved patterns:

- PAT-001 — Standard API Integration Pattern
- PAT-006 — Vendor Onboarding & Risk Assessment Pattern

#### 2.1.1 Requirements

To operationalize the architectural principles in Section 2.1, all third-party SaaS and external API integrations must meet a consistent set of enterprise integration requirements. These requirements establish a baseline for identity, trust-boundary security, data governance, interoperability, and operational resilience, and must be applied proportionate to integration criticality and data sensitivity.

**Identity and Access Control**: All SaaS access paths must use enterprise identity controls and least-privilege principles. Workforce access must use enterprise federation, and privileged access must enforce MFA. Machine-to-machine access must use approved authentication methods and managed credentials.

- **Standards link-out**: `SEC-14`, `SEC-01`, `SEC-13`, `INT-03`
- **Verification expectation**: Interface records include `auth_method`; evidence exists for federation/MFA enforcement and privileged access review.

**Network and Trust-Boundary Controls**: SaaS integration traffic must traverse approved enterprise trust boundaries and apply protocol-appropriate transport protection, endpoint authentication, and callback/webhook validation controls where applicable. High-risk integrations must use stronger boundary and connectivity controls as defined by enterprise security policy.

- **Standards link-out**: `INT-13`, `INT-04`, `INT-05`, `INT-14`
- **Verification expectation**: Trust-boundary approach and secure transport controls are documented with evidence for endpoint/callback validation where used.

**Integration Management and Visibility**: All external integrations must be explicitly declared, owned, and governed as managed enterprise interfaces. Integration characteristics (protocol, direction, frequency) and dependencies must be captured, and observability controls must support operations and incident response.

- **Standards link-out**: `INT-01`, `INT-02`, `INT-06`, `APP-06`
- **Verification expectation**: Required interface metadata is complete and current; monitoring/alerting evidence exists for critical integrations.

**Data Protection and Privacy**: Data exchanged with third parties must align to enterprise classification, minimization, and access control requirements. Sensitive or regulated data flows must implement controls commensurate with classification and be supported by clear handling and protection evidence.

- **Standards link-out**: `DATA-02`, `DATA-07`, `INT-03`, `INT-09`
- **Verification expectation**: Data classification is declared; sensitive flows show aligned authentication, minimization, and protection controls.

**Third-Party Risk and Compliance**: SaaS vendors and external service providers must complete enterprise onboarding and remain compliant with vendor governance requirements, including ownership, contractual security obligations, service/support expectations, and ongoing risk monitoring.

- **Standards link-out**: `VEND-01`, `VEND-02`, `VEND-03`, `VEND-04`, `VEND-08`, `VEND-11`
- **Verification expectation**: Vendor ownership, risk tiering, contract/security references, and review cadence evidence are recorded and retrievable.

### 2.2 Practical Examples

**Compliant Example:** A team integrates Salesforce through enterprise SSO/OAuth using Entra federation for workforce access and scoped machine credentials stored in an approved secrets vault. External API traffic is routed through approved trust boundaries, webhook signatures are validated, and TLS is enforced. The interface record includes classification, auth, protocol, direction, and evidence links; vendor onboarding and risk review artifacts are complete.

**Non-Compliant Example:** A team connects to a SaaS provider using a hardcoded API key in code/config and bypasses approved gateway controls by calling vendor endpoints directly. Local vendor accounts are used for privileged access without federation or MFA, webhook/callback requests are not validated, and no risk onboarding record exists. Required metadata and evidence are missing, creating unmanaged security, operational, and audit risk.

## 3. Applicability

This standard applies to all interfaces that integrate with third-party SaaS providers. It applies when: new SaaS integrations are created; existing SaaS integration methods are changed; sensitive data flows are introduced or modified; or critical dependency tiers are reassessed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

SaaS integrations declare trust boundary controls, identity controls, and operational controls appropriate to risk tier

### Required metadata fields

- `systems.provider`
- `interfaces.from_system`
- `interfaces.to_system`
- `interfaces.protocol`
- `interfaces.direction`
- `interfaces.auth_method`
- `interfaces.data_classification`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **NIST800-53r5-SC-7** (NIST) -- SC-7 Boundary Protection -- Requires monitoring and controlling communications at external boundaries and key internal boundaries; supports network segmentation and trust boundary controls.
- **NIST800-53r5-SC-8** (NIST) -- SC-8 Transmission Confidentiality and Integrity -- Requires protecting confidentiality/integrity of information in transit; supports interface encryption-in-transit standards.
- **NIST800-53r5-IA-2** (NIST) -- IA-2 Identification and Authentication (Organizational Users) -- Specifies identification and authentication requirements for organizational users including mechanisms such as multi-factor authentication; supports MFA requirements for privileged access.
- **ISO27002-2022-5.15** (ISO) -- Control 5.15 (Access control) -- Access control policy/rules aligned to business/security requirements; supports DATA-07.
- **ISO27002-2022-5.22** (ISO) -- Control 5.22 (Monitoring review and change management of supplier services) -- Requires monitoring and change management of supplier services; supports ongoing vendor oversight standards.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03
- SRD-01
- SRD-03
- SRO-02

#### 5.2.2 Related Standard

INT-01, INT-03, INT-13, SEC-14, VEND-02

#### 5.2.3 Satisfied by Patterns

PAT-001, PAT-006

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
