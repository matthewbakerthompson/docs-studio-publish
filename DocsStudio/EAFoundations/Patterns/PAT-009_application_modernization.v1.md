# PAT-009 — Application Modernization Baseline Pattern (v1)

This is a **reference pattern** for moving legacy applications toward a maintainable, observable target state: clear ownership and purpose, separation of concerns, externalized configuration, explicit dependencies, predictable failure handling, structured logging, and governed lifecycle transitions.

---

## Pattern metadata

- **Pattern ID**: `PAT-009`  
- **Name**: Application Modernization Baseline Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / Application Architecture  
- **Primary domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**

- Legacy applications often accumulate unclear boundaries, embedded configuration, implicit dependencies, inconsistent error handling, and logging that cannot support incident response or risk review. Modernization work then becomes a sequence of risky “big bang” releases instead of an incremental, measurable path.

**Outcome**

- A modernization baseline where the application (or bounded slice of it) has documented ownership and purpose, responsibilities aligned to components or services, configuration supplied from approved stores, dependencies declared for impact analysis, errors classified and surfaced predictably, logs suitable for operations and security monitoring, and lifecycle states that gate production change.

---

## 2) When to use / when not to use

**Use this pattern when**

- You are planning or executing modernization of a legacy system (strangler decomposition, replatform, rehost with architectural hardening, or incremental service extraction).
- You need a consistent EA-ready package for demos: assessment inputs, target-state sketch, and adoption evidence tied to application architecture standards.

**Do not use this pattern when**

- The effort is purely infrastructure or data-platform provisioning with no change to application structure (use a platform deployment pattern instead).
- The change is only a standard API or event integration between already-modern components (use the relevant integration pattern).

**Applicability rules (lightweight)**

- If `systems.*` or portfolio records are updated for modernization scope, ownership, or lifecycle, this pattern is recommended as the application-layer companion to platform and security patterns.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**

- `APP-01` — Application ownership must be defined  
- `APP-02` — Applications must have a defined purpose and scope  
- `APP-03` — Application responsibilities must be clearly separated  
- `APP-04` — Configuration must be externalized from application code  
- `APP-05` — Applications must be designed to support change  
- `APP-06` — Application dependencies must be explicit  
- `APP-07` — Applications must handle errors and failures predictably  
- `APP-08` — Application logging must support operations and risk management  
- `APP-09` — Application lifecycle states must be managed  
- `APP-10` — Redundant application capabilities must be evaluated  

**Derived from principles (IDs)**

- `BSA-01` — Anchor decisions in business outcomes and measurable value  
- `BSA-03` — Make trade-offs explicit  
- `BSA-04` — Align architecture to how the organization operates  
- `SRC-01` — Prefer clarity and consistency in how we describe systems  
- `SRC-02` — Reuse proven approaches where they fit  
- `SRC-03` — Favor consistent approaches across the enterprise  

---

## 4) Architecture (high-level design)

**Core components**

- **Legacy application boundary**: the current deployable unit (monolith or distributed legacy) under modernization.  
- **Target services / modules**: bounded capabilities extracted or isolated behind stable contracts (APIs, events, or shared libraries with explicit boundaries).  
- **Configuration plane**: central config or feature flags; secrets remain in an approved vault (see `PAT-010`).  
- **Dependency graph**: declared upstream/downstream systems and platform services.  
- **Logging & monitoring**: structured logs, metrics, traces, and dashboards aligned to modernization milestones.  

**Mermaid (modernization architecture — decomposition, services, config, logging, monitoring)**

```mermaid
flowchart TB
  subgraph Legacy["Legacy application boundary"]
    L1[Presentation / channels]
    L2[Domain logic cluster]
    L3[Integration adapters]
    L4[Data access layer]
  end

  subgraph Target["Target modernization slice"]
    S1[Service A API]
    S2[Service B worker]
    S3[Strangler facade / BFF]
  end

  CFG[(Configuration store<br/>feature flags)]
  VLT[(Secrets vault<br/>see PAT-010)]
  LOG[(Log aggregation)]
  MET[(Metrics + traces)]
  DASH[Dashboards + alerts]

  L1 --> S3
  L2 --> S1
  L3 --> S2
  S3 --> S1
  S3 --> S2

  S1 --> CFG
  S2 --> CFG
  S1 --> VLT
  S2 --> VLT

  Legacy --> LOG
  Target --> LOG
  Target --> MET
  MET --> DASH
  LOG --> DASH
```

**Mermaid (modernization assessment workflow — sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant PO as Portfolio / product owner
  participant EA as EA / application architect
  participant SQ as Delivery squad
  participant DC as Discovery toolchain
  participant AR as Architecture review
  participant WM as Work management

  PO->>EA: Nominate system (scope + drivers)
  EA->>SQ: Kickoff assessment (SLOs, data class)
  SQ->>DC: Pull inventory (components, interfaces)
  DC-->>SQ: Evidence pack (deps, hotspots)
  SQ->>EA: Draft baseline (ownership, purpose)
  EA->>AR: Target-state sketch + increments
  AR-->>EA: Decision + conditions (sec/ops)
  EA->>WM: Record outcomes + milestone backlog
  WM-->>SQ: Approved modernization backlog
  Note over SQ,WM: Increments update config, logging,<br/>error taxonomy, lifecycle state
```

**Data flows**

- Discovery tools and CMDB → assessment evidence → architecture decisions → backlog and implementation increments.  
- Runtime: applications read non-secret configuration from the configuration plane; secrets from vault; telemetry to logging and monitoring.

**Key decisions**

- **Decision**: Prefer strangler-style extraction with explicit contracts over undifferentiated “lift and shift” when business risk tolerates incremental delivery.  
  - **Rationale**: Reduces blast radius, creates measurable milestones, and aligns with `APP-05` / `APP-09`.  
  - **Trade-offs**: Requires sustained integration discipline between old and new paths until cutover.

- **Decision**: Treat logging and error taxonomy as part of the first modernization increment, not a final polish step.  
  - **Rationale**: Incidents during migration are common; `APP-07` / `APP-08` must be usable from day one of partial cutover.  
  - **Trade-offs**: Some legacy frameworks need adapter investment up front.

---

## 5) Pattern steps (how to implement)

1. **Establish ownership and purpose**  
   - Record product/service owner, engineering owner, and escalation path.  
   - Write a one-page purpose statement: users, outcomes, in-scope capabilities, and explicit non-goals (`APP-01`, `APP-02`).

2. **Map the legacy boundary and responsibilities**  
   - Document modules or layers and assign single responsibility goals per future component or service (`APP-03`).  
   - Identify redundant or overlapping capabilities for consolidation or retirement (`APP-10`).

3. **Externalize configuration**  
   - Move environment-specific values to approved configuration mechanisms; keep code free of environment literals (`APP-04`).  
   - Pair with `PAT-010` for secrets (never co-mingled with general config in source control).

4. **Declare dependencies**  
   - Enumerate systems, interfaces, libraries, and platform services with direction and criticality (`APP-06`).  
   - Link to interface records or architecture diagrams used in demos.

5. **Define error handling and degradation**  
   - Classify errors (client, server, dependency, data); define user-visible behavior and retry boundaries (`APP-07`).  
   - Document behavior when downstream modernization slices are unavailable.

6. **Implement operational logging**  
   - Standardize correlation identifiers, key business events (without sensitive payload), and security-relevant events (`APP-08`).  
   - Wire dashboards for the strangler path and legacy path during dual-run.

7. **Manage lifecycle states**  
   - Define states (e.g., discovery, in modernization, dual-run, deprecated) and promotion criteria (`APP-09`).  
   - Gate production traffic shifts on verification evidence from section 7.

8. **Plan increments and cutover**  
   - Sequence releases that shrink the legacy surface area; capture rollback triggers.  
   - Revisit redundancy and portfolio fit after each milestone (`APP-10`).

---

## 6) Required configuration / standards-aligned defaults

**Required**

- Documented owners and purpose aligned to portfolio records.  
- Externalized non-secret configuration for all environments touched by the demo path.  
- Declared dependencies for systems involved in the modernization scope.  
- Structured logging baseline and dashboards for the dual-run period.  
- Lifecycle state and promotion criteria documented before production traffic moves.

**Recommended**

- Feature flags for toggling strangler routes and controlled rollouts.  
- Architecture decision records (ADRs) for major boundary moves.  
- Automated dependency and configuration drift checks in CI.

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**

- `systems` identifiers and ownership fields (as used in your catalog).  
- Purpose / scope summary (link to architecture summary or wiki).  
- Dependency list mapping to `APP-06` evidence (CMDB, interface catalog, or diagram).  
- Configuration source references (repo paths, config service keys, or parameter store namespaces).  
- Logging schema or sample queries proving correlation id and error class coverage.  
- Lifecycle state and date of last transition.

**Verification rules (suggested)**

- Presence: ownership and purpose populated before funding increments.  
- Cross-check: declared dependencies match discovered interfaces within tolerance; gaps require explicit waivers.  
- Conditional: if regulated data in scope, logging must exclude prohibited fields and reference data classification handling.

**Evidence**

- Link to strangler or target-state diagram.  
- Dashboard and alert policy links for dual-run.  
- Sample runbook excerpt for rollback and failure modes.

---

## 8) Operational considerations

- **Dual-run operations**: maintain clear ownership for incidents affecting both legacy and new paths; avoid ambiguous on-call boundaries.  
- **Observability parity**: legacy and new code paths should expose comparable signals until cutover completes.  
- **Change cadence**: smaller releases reduce risk; align change windows with dependency teams.  
- **Knowledge transfer**: document “sharp edges” of legacy behavior discovered during assessment for future maintainers.

---

## 9) Security & risk considerations

- **Attack surface during migration**: temporary bridges and facades can become persistent weak points; time-bound their existence and review permissions.  
- **Secrets**: modernization must not copy secrets into new repos; use centralized secret patterns (`PAT-010`).  
- **Data minimization**: when extracting services, only move data required for the bounded context; review classification impact.  
- **Access control**: align roles for new services with least privilege; avoid reusing legacy super-roles by default.

---

## 10) Compliance notes / exceptions

- Where legacy constraints prevent full externalization or structured logging in one increment, document compensating controls, residual risk, and a dated remediation milestone.  
- Portfolio redundancy decisions (`APP-10`) may require business stakeholder sign-off when retiring overlapping capabilities affects regulatory reporting or customer contracts.
