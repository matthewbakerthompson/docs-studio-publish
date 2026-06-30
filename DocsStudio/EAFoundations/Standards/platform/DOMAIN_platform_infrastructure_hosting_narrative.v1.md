---
title: "Platform, Infrastructure & Hosting Domain Narrative"
domain: "Platform Infrastructure & Hosting"
status: Active
version: v1.0
owner: EA
---

# Platform, Infrastructure & Hosting Domain Narrative

## Why This Domain Exists

Platform, Infrastructure & Hosting standards ensure the technical foundations of enterprise systems are explicit, secure, recoverable, and maintainable. This domain protects the runtime substrate that applications depend on.

## The Narrative

The Platform domain begins by making hosting and foundational dependencies visible, because hidden runtime assumptions create avoidable risk. Once that visibility exists, the standards establish configuration, encryption, backup, environment separation, segmentation, and key management expectations. As the domain matures, it adds vulnerability management, baseline consistency, and cost governance so the platform estate remains both secure and sustainable.

This domain gives architecture an operationally real footing: where systems run, what they rely on, and whether the infrastructure is controlled well enough to support business-critical services.

## How The Standards Work Together

- `PLAT-01` and `PLAT-02` establish hosting and dependency clarity.
- `PLAT-03`, `PLAT-04`, `PLAT-05`, `PLAT-07`, `PLAT-08`, and `PLAT-10` define baseline platform control expectations.
- `PLAT-06`, `PLAT-09`, `PLAT-11`, and `PLAT-12` strengthen ongoing hardening, baseline consistency, and cost governance.

## Standards In This Domain

- `PLAT-01` — Hosting model and provider must be declared for systems
- `PLAT-02` — Platform dependencies must be explicit
- `PLAT-03` — Configuration management must be used for platform components
- `PLAT-04` — Sensitive data stores must use encryption at rest
- `PLAT-05` — Backup and restore must be implemented for critical tiers
- `PLAT-06` — Vulnerability monitoring and remediation expectations should exist
- `PLAT-07` — Environment separation must be maintained for critical systems
- `PLAT-08` — Network boundaries and segmentation should be designed for risk
- `PLAT-09` — Systems should support cost allocation through tagging and ownership metadata
- `PLAT-10` — Cryptographic key management must be defined for sensitive assets
- `PLAT-11` — Standard platform baselines should be used for critical services
- `PLAT-12` — Patch and vulnerability remediation expectations should be defined

## Cross-Domain Handoffs

- **Application Architecture**: where application dependencies on platform services are modeled.
- **Security & Risk Architecture**: where encryption, segmentation, vulnerability, and key controls overlap.
- **ORL**: where backup, restore, and runtime resilience become production commitments.

## Patterns That Commonly Support This Domain

- `PAT-004` — Platform Service Provisioning Pattern
- `PAT-007` — Critical System Operability Baseline

## Review Lens

When reviewing a change through the Platform lens, ask:

- Is hosting and provider context explicit?
- Are platform dependencies visible?
- Are baseline controls for separation, encryption, backup, and configuration in place?
- Is the platform secure and supportable over time?
