---
title: "Data Architecture & Information Domain Narrative"
domain: "Data Architecture & Information"
status: Active
version: v1.0
owner: DG
---

# Data Architecture & Information Domain Narrative

## Why This Domain Exists

Data Architecture & Information standards exist to ensure data is owned, understood, protected, and usable over time. This domain protects data as an enterprise asset rather than a byproduct of individual systems.

## The Narrative

The Data domain starts by establishing accountability: important data must have owners and stewards, and its classification must be explicit. Once ownership and sensitivity are clear, the standards focus on how data moves, where the authoritative source lives, and how duplication, access, retention, and lineage are governed. Finally, the domain strengthens long-term usability by requiring meaningful structure, controlled analytical use, and data quality expectations where business risk demands it.

Together, these standards tell a story of data as something that must be intentionally designed, not merely stored. They create the conditions for interoperability, trust, and defensible reporting across the enterprise.

## How The Standards Work Together

- `DATA-01` and `DATA-02` define accountability and sensitivity.
- `DATA-03`, `DATA-04`, `DATA-05`, and `DATA-10` govern source, movement, duplication, and traceability.
- `DATA-06`, `DATA-07`, and `DATA-08` shape usability, access, and lifecycle handling.
- `DATA-09` and `DATA-11` govern responsible use and critical quality expectations.

## Standards In This Domain

- `DATA-01` — Data ownership and stewardship must be defined
- `DATA-02` — Data must be classified and handled appropriately
- `DATA-03` — Authoritative sources of data must be identified
- `DATA-04` — Data movement must be intentional and documented
- `DATA-05` — Data duplication must be minimized and understood
- `DATA-06` — Data structures and definitions must be understandable
- `DATA-07` — Data access must be controlled and appropriate
- `DATA-08` — Data retention and disposal must be managed
- `DATA-09` — Analytical and operational data uses must be delineated
- `DATA-10` — Data lineage and traceability must be supported where required
- `DATA-11` — Data quality expectations should be defined for critical datasets

## Cross-Domain Handoffs

- **Integration & Interface**: when data moves between systems or across trust boundaries.
- **Security & Risk Architecture**: when classification drives access, leakage, and protection controls.
- **Vendor & External Dependency**: when third parties process or host enterprise data.
- **Governance / Risk**: when evidence, traceability, and control obligations must be demonstrated.

## Patterns That Commonly Support This Domain

- `PAT-001` — Standard API Integration Pattern
- `PAT-002` — Event Streaming Integration Pattern
- `PAT-005` — Operational to Analytical Data Pipeline Pattern

## Review Lens

When reviewing a change through the Data lens, ask:

- Is ownership and stewardship explicit?
- Is classification appropriate?
- Is movement intentional and traceable?
- Is duplication justified and controlled?
- Can the organization explain where the data came from and how it should be used?
