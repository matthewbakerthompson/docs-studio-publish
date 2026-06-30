---
title: "Security & Risk Architecture Domain Narrative"
domain: "Security & Risk Architecture"
status: Active
version: v1.0
owner: InfoSec
---

# Security & Risk Architecture Domain Narrative

## Why This Domain Exists

Security & Risk Architecture standards exist to ensure that identity, access, protection, and risk controls are addressed as design concerns rather than bolted on later. This domain protects the enterprise from preventable exposure created by weak control design.

## The Narrative

The Security domain starts with the basics of controlled access: authentication, least privilege, secrets, and privileged access expectations. Once those foundations are in place, the standards expand into vulnerability practices, threat/risk assessment, leakage protection, auditability, testing, remediation, and secure handling of sensitive data. Recent SaaS-focused controls extend the narrative to federated access and governed third-party connectivity.

What makes this domain distinct is that it does not stand alone; it shapes the security obligations of other domains. Integration, Vendor, Platform, Data, and ORL all depend on Security standards to define the minimum acceptable protection baseline.

## How The Standards Work Together

- `SEC-01`, `SEC-02`, `SEC-03`, `SEC-13`, `SEC-14`, `SEC-15`, `SEC-16`, and `SEC-17` establish identity, privilege, and access foundations.
- `SEC-04`, `SEC-05`, `SEC-08`, `SEC-09`, and `SEC-12` drive proactive security assurance and remediation discipline.
- `SEC-06`, `SEC-07`, `SEC-10`, and `SEC-11` protect sensitive data and auditability in operation.

## Standards In This Domain

- `SEC-01` — Identity and authentication must be defined for access paths
- `SEC-02` — Least privilege must be enforced for privileged access
- `SEC-03` — Secrets and credentials must be managed securely
- `SEC-04` — Vulnerability monitoring and scanning should be performed
- `SEC-05` — Threat modeling or risk assessment must be performed for high-impact changes
- `SEC-06` — Data leakage prevention controls must exist for regulated flows
- `SEC-07` — Security logging and audit trails must support investigation for critical assets
- `SEC-08` — Security testing should be performed for high-impact application changes
- `SEC-09` — Vulnerability remediation SLAs should be defined for critical tiers
- `SEC-10` — Secrets must be centrally managed and rotated for critical systems
- `SEC-11` — Regulated data should not be used in non-production without controls
- `SEC-12` — Cryptographic key management should include lifecycle controls
- `SEC-13` — Multi-factor authentication must be used for privileged access
- `SEC-14` — Third-party SaaS access must use enterprise federation
- `SEC-15` — Identity lifecycle events must be governed and traceable
- `SEC-16` — Access certifications must be performed for critical and regulated access
- `SEC-17` — Privileged access must use approved PAM and break-glass controls

## Cross-Domain Handoffs

- **Integration & Interface**: where trust-boundary, transit, and identity controls become interface obligations.
- **Data Architecture & Information**: where classification and access design become protection requirements.
- **Vendor & External Dependency**: where third-party control expectations are established and evidenced.
- **Platform**: where encryption, segmentation, and hardening overlap.

## Patterns That Commonly Support This Domain

- `PAT-001` — Standard API Integration Pattern
- `PAT-006` — Vendor Onboarding & Risk Assessment Pattern
- `PAT-007` — Identity & Access Management Pattern

## Review Lens

When reviewing a change through the Security lens, ask:

- Is identity and access control appropriate to risk?
- Are secrets and sensitive data handled safely?
- Are control gaps assessed early rather than after deployment?
- Can the organization detect, investigate, and remediate issues reliably?
