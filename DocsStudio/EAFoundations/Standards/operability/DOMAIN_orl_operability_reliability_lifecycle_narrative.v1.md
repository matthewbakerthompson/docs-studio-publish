---
title: "ORL Domain Narrative"
domain: "Operability Reliability & Lifecycle"
status: Active
version: v1.0
owner: EA
---

# ORL Domain Narrative

## Why This Domain Exists

ORL exists to ensure critical services can be operated, monitored, recovered, and improved safely in production. This domain is where architectural intent becomes real operational capability.

## The Narrative

The ORL domain starts with the idea that critical systems must be clearly tiered and owned so support expectations are not ambiguous. From that base, the standards establish the operational minimums that allow teams to detect failures, respond to incidents, recover from disruption, and manage production change responsibly. As the domain matures, it extends into continuous compliance, service level expectations, dependency monitoring, learning from incidents, and maintaining discoverable documentation. In other words, ORL is the standards narrative for what it takes to keep a system alive and supportable after go-live.

This domain is especially important because design quality alone is not enough; systems must remain reliable under pressure, failure, and change.

## How The Standards Work Together

- `OPS-01` establishes service tiering and operational ownership.
- `OPS-02`, `OPS-03`, and `OPS-04` define the minimum conditions for visibility, response, and recovery.
- `OPS-05`, `OPS-06`, and `OPS-11` govern production change discipline and continuous assurance.
- `OPS-07`, `OPS-08`, `OPS-09`, `OPS-10`, and `OPS-12` strengthen operability maturity over time.

## Standards In This Domain

- `OPS-01` — Critical systems must have service tiering and operational ownership
- `OPS-02` — Critical systems must have monitoring alerting and log retention
- `OPS-03` — Critical systems must have incident response readiness
- `OPS-04` — Critical systems must meet recovery expectations
- `OPS-05` — Operational changes must be automated and traceable
- `OPS-06` — Compliance verification should be continuous for critical assets
- `OPS-07` — Critical systems should define SLOs and escalation expectations
- `OPS-08` — Capacity and performance expectations should be considered for critical systems
- `OPS-09` — Dependency and supplier monitoring should be defined for critical services
- `OPS-10` — Post-incident reviews should be performed for high-impact incidents
- `OPS-11` — Release and operational change procedures should support safe rollback
- `OPS-12` — Operational documentation should be discoverable for critical services

## Cross-Domain Handoffs

- **Application Architecture**: where runtime behavior, errors, and logging originate.
- **Platform, Infrastructure & Hosting**: where backup, environment, and technical resilience controls live.
- **Security & Risk Architecture**: where incident, audit, and control monitoring overlaps.
- **Governance / Risk**: where operational evidence and review cadence become auditable.

## Patterns That Commonly Support This Domain

- `PAT-001` — Standard API Integration Pattern
- `PAT-007` — Critical System Operability Baseline

## Review Lens

When reviewing a change through the ORL lens, ask:

- Is the service tier and ownership explicit?
- Can the team detect, respond to, and recover from failure?
- Are production changes controlled and reversible?
- Are dependencies and operational documents visible?
- Is there evidence that the service can be supported sustainably?
