---
title: "Integration & Interface Domain Narrative"
domain: "Integration & Interface"
status: Active
version: v1.0
owner: EA
---

# Integration & Interface Domain Narrative

## Why This Domain Exists

Integration & Interface standards exist to make system connectivity explicit, secure, observable, and evolvable. This domain protects the seams between systems, where many architecture, security, and operational risks emerge.

## The Narrative

The Integration domain begins with basic visibility: every interface should be inventoried, owned, and described using consistent metadata. Once the interface is visible, the standards layer in design and control expectations: protocol clarity, classification, authentication, protection in transit, safe failure behavior, and observability. Beyond security and reliability, the domain also governs how interfaces evolve over time through contracts, versioning, lifecycle review, and retirement. Recent additions for SaaS and external integrations extend that story to trust-boundary enforcement and control profiles for third-party connectivity.

Taken together, these standards make integrations part of the governed architecture rather than hidden implementation details. They reduce fragility, improve troubleshooting, and create a shared language for internal and external connectivity.

## How The Standards Work Together

- `INT-01` and `INT-02` define inventory and core interface metadata.
- `INT-03`, `INT-04`, `INT-05`, `INT-09`, `INT-13`, and `INT-14` govern trust, protection, and safe behavior.
- `INT-06`, `INT-07`, `INT-08`, `INT-10`, and `INT-11` strengthen runtime visibility and design discipline.
- `INT-12` closes the lifecycle by ensuring intentional review and retirement.

## Standards In This Domain

- `INT-01` — Interfaces must be inventoried and owned
- `INT-02` — Interfaces must declare protocol frequency and direction
- `INT-03` — Sensitive interfaces must declare classification and authentication
- `INT-04` — Interfaces must protect data in transit
- `INT-05` — Interfaces must be designed for safe failure modes
- `INT-06` — Integrations must be observable
- `INT-07` — Interface changes must be versioned and communicated
- `INT-08` — Interfaces must have an explicit contract appropriate to protocol
- `INT-09` — Interfaces must minimize data exposure
- `INT-10` — Critical interfaces should define throughput and protection expectations
- `INT-11` — Interfaces should support safe retry and idempotency where appropriate
- `INT-12` — Interfaces must be reviewed and retired intentionally
- `INT-13` — External SaaS integrations must enforce trust boundary controls
- `INT-14` — SaaS integrations must follow the enterprise control profile

## Cross-Domain Handoffs

- **Application Architecture**: where system structure becomes interface dependency.
- **Security & Risk Architecture**: where authentication, trust boundaries, and sensitive-flow controls are enforced.
- **Vendor & External Dependency**: where external providers become governed integration participants.
- **ORL**: where observability and incident readiness become mandatory for critical flows.

## Patterns That Commonly Support This Domain

- `PAT-001` — Standard API Integration Pattern
- `PAT-002` — Event Streaming Integration Pattern
- `PAT-003` — Secure Batch File Transfer Integration Pattern
- `PAT-006` — Vendor Onboarding & Risk Assessment Pattern

## Review Lens

When reviewing a change through the Integration lens, ask:

- Is the interface visible and owned?
- Is the protocol and contract explicit?
- Are trust boundaries and security controls appropriate?
- Can failures be contained and diagnosed?
- Is the integration evolvable without breaking consumers unexpectedly?
