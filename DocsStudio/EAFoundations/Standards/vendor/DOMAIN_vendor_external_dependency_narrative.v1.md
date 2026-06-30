---
title: "Vendor & External Dependency Domain Narrative"
domain: "Vendor & External Dependency"
status: Active
version: v1.0
owner: EA
---

# Vendor & External Dependency Domain Narrative

## Why This Domain Exists

Vendor & External Dependency standards exist to ensure third-party services are treated as governed enterprise dependencies rather than informal procurement or technical shortcuts. This domain protects the organization from unmanaged external dependency risk.

## The Narrative

The Vendor domain begins with visibility and accountability: external services must be identified, owned, and contractually bounded. From there, the standards establish monitoring, supply chain risk assessment, service level expectations, continuity, data return, subprocessor disclosure, and notification duties for meaningful vendor changes. Over time, this creates a governed picture of who the organization depends on externally, what risks those dependencies introduce, and how the enterprise remains resilient if those providers fail or change.

This domain is especially important in modern architectures because external services often become mission-critical faster than governance catches up. Vendor standards close that gap.

## How The Standards Work Together

- `VEND-01` and `VEND-02` define ownership and contract security expectations.
- `VEND-03`, `VEND-04`, `VEND-07`, and `VEND-08` govern monitoring, risk tiering, and service expectations.
- `VEND-05`, `VEND-09`, `VEND-10`, `VEND-11`, and `VEND-12` address continuity, exit, downstream risk, and change visibility.

## Standards In This Domain

- `VEND-01` — External services must be identified and owned
- `VEND-02` — Supplier agreements must include security requirements
- `VEND-03` — Supplier services must be monitored and change-managed
- `VEND-04` — ICT supply chain risk should be managed for critical vendors
- `VEND-05` — Exit plans must exist for critical external dependencies
- `VEND-06` — Third-party components should be tracked for critical systems
- `VEND-07` — Supplier relationships should be inventoried and risk-tiered
- `VEND-08` — Supplier service levels and support expectations should be defined for critical dependencies
- `VEND-09` — Vendor data return and deletion expectations must be defined
- `VEND-10` — Vendor continuity expectations should exist for critical services
- `VEND-11` — Subprocessors and downstream dependencies should be disclosed for critical vendors
- `VEND-12` — Vendor change notification expectations should exist for critical dependencies

## Cross-Domain Handoffs

- **Integration & Interface**: where external services become actual technical integrations.
- **Security & Risk Architecture**: where identity, supply chain, and control obligations become enforceable.
- **Data Architecture & Information**: where vendors process, store, or transfer regulated information.
- **Governance / Risk**: where waivers, evidence, and risk acceptance must be recorded.

## Patterns That Commonly Support This Domain

- `PAT-006` — Vendor Onboarding & Risk Assessment Pattern

## Review Lens

When reviewing a change through the Vendor lens, ask:

- Is the external dependency visible and owned?
- Are contract and security expectations explicit?
- Is the vendor tiered appropriately by risk?
- Can the organization monitor, challenge, or exit the relationship if needed?
