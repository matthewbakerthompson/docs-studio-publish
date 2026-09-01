# PAT-012 — Governance & Compliance Baseline Pattern (v1)
This is a **reference pattern** teams can copy to embed governance controls into delivery workflows: standards evaluation, controlled exceptions, durable evidence, measurable compliance, and transparent reporting to architecture and risk forums.

---

## Pattern metadata

- **Pattern ID**: `PAT-012`  
- **Name**: Governance & Compliance Baseline Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / Architecture Governance  
- **Primary domain**: Governance & Risk  
- **TOGAF domain**: Business Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Delivery teams experience governance as late-stage paperwork: standards are discovered after design is fixed, waivers are informal, evidence scatters across tickets and drives, and leadership lacks a consistent view of risk-weighted compliance.

**Outcome**
- Governance becomes a thin, repeatable layer in the delivery pipeline—initiatives are classified early, standards applicability is explicit, exceptions are time-bound and traceable, evidence is retained in known locations, and dashboards show posture by product, domain, and standard.

---

## 2) When to use / when not to use

**Use this pattern when**
- You are starting or materially changing an initiative that must demonstrate alignment to enterprise standards (new product, major migration, vendor substitution, regulated scope).
- You need a common checkpoint model across portfolios for EA, risk, and audit readiness.

**Do not use this pattern when**
- The work is trivial maintenance with no standards touchpoints and no change to compliance scope (use lightweight change records only).
- The question is purely technical implementation detail already covered by a single deep pattern (for example, only API contract mechanics—use `PAT-001` as primary).

**Applicability rules (lightweight)**
- If a change updates architecture baselines, standards applicability matrices, or exception registers, this pattern is recommended.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- `GOV-01` — Governance scope and roles defined for architecture decisions
- `GOV-02` — Standards catalog maintained and versioned
- `GOV-03` — Initiatives evaluated against applicable standards early
- `GOV-04` — Exceptions and waivers recorded with owner, rationale, and expiry
- `GOV-05` — Evidence of control implementation retained and discoverable
- `GOV-06` — Compliance posture measured on a defined cadence
- `GOV-07` — Reporting consumed by portfolio and risk governance forums
- `GOV-08` — Non-compliance triggers remediation or escalation paths
- `GOV-09` — Traceability from requirement to evidence artifact
- `GOV-10` — Training and guidance available for teams applying governance
- `GOV-11` — Tooling and workflows support automation where feasible
- `GOV-12` — Periodic review of governance effectiveness and updates to process

**Derived from principles (IDs)**
- `BSA-04` — Align architecture to how the organization operates
- `SRO-03` — Make operability a first-class concern (governance as operational workflow, not only intent)
- `SRO-04` — Prefer measurable, observable outcomes over ambiguous sign-offs

---

## 4) Architecture (high-level design)

**Core components**
- **Initiative record**: charter, scope, data classes, criticality, and delivery cadence—feeds applicability analysis (`GOV-03`).
- **Standards catalog & applicability engine**: versioned standards, patterns, and mapping rules by initiative type (`GOV-02`).
- **Evaluation workflow**: architecture review, security review, and domain checks produce PASS / COND / FAIL per standard (`GOV-03`, `GOV-09`).
- **Waiver / permit service**: time-bound exceptions with compensating controls, approvers, and renewal (`GOV-04`, `GOV-08`).
- **Evidence repository**: immutable or versioned store (ticket links, scans, configs, test reports) with retention aligned to policy (`GOV-05`).
- **Compliance dashboard**: aggregates assertions, waivers, and evidence coverage for portfolios (`GOV-06`, `GOV-07`).

**Mermaid (governance workflow — portfolio view)**

```mermaid
flowchart LR
  subgraph Init["Initiative"]
    IR["Initiative record\n(scope, class, tier)"]
  end

  subgraph Eval["Standards evaluation"]
    AC["Standards catalog\n(GOV-02)"]
    APP[Applicability rules]
    CHK[Checkpoints & reviews]
    AC --> APP
    IR --> APP
    APP --> CHK
  end

  subgraph Exc["Waiver / permit"]
    W["Waiver register\n(owner, expiry, controls)"]
    CHK -->|gap| W
    CHK -->|pass| EVD
  end

  subgraph Cap["Evidence capture"]
    EVD[(Evidence store\nconfigs, scans, tickets)]
  end

  subgraph Dash["Compliance dashboard"]
    D[Posture by product /\nstandard / domain]
    EVD --> D
    W --> D
  end

  CHK -->|artifacts| EVD
```

**Mermaid (governance checkpoint flow — sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant L as Delivery lead
  participant E as EA / governance
  participant R as Risk / security delegate
  participant A as Automated checks
  participant G as Governance tool / register
  participant D as Compliance dashboard

  L->>G: Register initiative + scope + tier
  G-->>E: Notify applicable standards set
  E->>G: Confirm applicability matrix (versioned)
  L->>A: Run pipeline governance gates (lint, policy, SBOM, etc.)
  A-->>G: Publish machine-readable results
  L->>E: Request architecture checkpoint
  E->>R: Pull security/risk inputs (parallel where possible)
  alt Standard not met
    R-->>E: Findings + required controls
    E->>G: Open waiver / permit workflow
    G-->>L: Conditional proceed + expiry + tasks
  else Standard met
    E->>G: Record PASS + evidence links
  end
  G-->>D: Refresh posture metrics (coverage, waivers, drift)
  Note over L,D: Audit trail: who decided, when,<br/>what evidence, what exception window
```

**Data flows**
- Initiative metadata → applicability matrix → checkpoint outcomes → evidence pointers → dashboard aggregates.
- Automation emits signed or attributable results into the same evidence channel as human reviews (`GOV-11`, `GOV-09`).

**Key decisions**
- **Decision**: Single system of record for waiver metadata and evidence links (may be federated storage but one index).
  - **Rationale**: Satisfies `GOV-04`, `GOV-05`, and `GOV-09` without scavenger hunts.
  - **Trade-offs**: Requires discipline and occasional migration from legacy spreadsheets.
- **Decision**: Time-bound waivers with mandatory renewal or re-architecture milestone (`GOV-08`).
  - **Rationale**: Prevents “permanent temporary” non-compliance.
  - **Trade-offs**: Teams must plan remediation capacity before expiry.

---

## 5) Pattern steps (how to implement)

1. **Register the initiative**
   - Capture scope, systems touched, data classes, regulatory context, and criticality (`GOV-01`, `GOV-03`).

2. **Bind standards version**
   - Pin the catalog version used for evaluation; record pattern selections (`GOV-02`).

3. **Run applicability analysis**
   - Produce a matrix: standard × applies (Y/N/NA) × rationale; route to domain reviewers (`GOV-03`).

4. **Execute checkpoints**
   - Gate at architecture-ready, build-ready, and release-ready minimum; align depth to tier (`GOV-03`, `GOV-11`).

5. **Capture evidence**
   - For each PASS or COND item, store durable links (repo tag, scan output, ticket, signed PDF) with retention class (`GOV-05`, `GOV-09`).

6. **Manage waivers**
   - For each FAIL with proceed decision: compensating controls, owner, expiry, reporting cadence (`GOV-04`, `GOV-08`).

7. **Measure and report**
   - Dashboards by portfolio; export for risk committees and audits; track drift when standards update (`GOV-06`, `GOV-07`).

8. **Improve the process**
   - Quarterly retrospective on cycle time, false positives, and tooling gaps; update guidance (`GOV-10`, `GOV-12`).

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Published roles: who can approve waivers, who owns standards interpretation, who owns evidence retention (`GOV-01`).
- Versioned standards catalog accessible to delivery teams (`GOV-02`).
- Initiative-to-evidence traceability fields in the governance tool (`GOV-09`).
- Waiver register with expiry and escalation path (`GOV-04`, `GOV-08`).

**Recommended**
- Automated policy checks in CI/CD for infrastructure and application baselines (`GOV-11`).
- API or export from governance tool to GRC or audit workspaces (`GOV-07`).
- Playbooks for common initiative types (SaaS, data platform, customer-facing app) (`GOV-10`).

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**
- Initiative id, owner, tier, and linked systems or products.
- Standards catalog version id and applicability matrix snapshot id (`GOV-02`, `GOV-03`).
- Checkpoint outcomes per material standard (PASS / COND / FAIL) with timestamps (`GOV-03`).
- Evidence links per outcome; retention class where regulated (`GOV-05`).
- Waiver ids with approvers, compensating controls, and expiry (`GOV-04`).
- Dashboard export or screenshot id for reporting cycle (`GOV-06`, `GOV-07`).

**Verification rules (suggested)**
- Presence: every in-scope standard has outcome or explicit NA with approver.
- Conditional: any FAIL in production path requires waiver or remediation ticket linkage (`GOV-08`).
- Integrity: evidence links resolve and point to immutable artifacts (commit SHA, published scan).

**Evidence**
- Architecture decision record or review minutes.
- Pipeline policy evaluation logs.
- Waiver PDF or workflow completion record.

---

## 8) Team implementation template (copy/paste)

Use this template to capture implementation-specific metadata and connect each applicable standard to proof.

```yaml
pattern_application:
  pattern_id: PAT-012
  implementation_name: "<initiative or product name>"
  change_reference: "<ticket/epic/cr-id>"
  implementation_owner_org_id: "<ORG-ID>"
  implementation_owner_contact: "<team alias>"

  initiative:
    initiative_id: "<required>"
    criticality_tier: "<low|medium|high|critical>"
    regulatory_context: ["<none|HIPAA|PCI|...>"]
    linked_system_ids:
      - "<required when applicable>"

  standards_binding:
    catalog_version_id: "<GOV-02>"
    applicability_matrix_snapshot_id: "<GOV-03>"

  checkpoints:
    - name: "architecture_ready"
      date: "<ISO date>"
      participants: ["<roles>"]
    - name: "release_ready"
      date: "<ISO date>"
      participants: ["<roles>"]

  evidence:
    store_location: "<url or system id>"
    artifacts:
      - artifact_id: "<id>"
        standard_ids: ["<list>"]
        retention_class: "<operational|regulated|...>"
        immutable_ref: "<commit/tag/scan id>"

  waivers:
    - waiver_id: "<id or null>"
      standards_affected: ["<list>"]
      expiry_date: "<ISO date>"
      compensating_controls: ["<list>"]
      approvers: ["<ids>"]

  reporting:
    last_dashboard_export_id: "<GOV-07>"
    last_cadence_measurement_date: "<GOV-06>"

  standards_assertions:
    - standard_id: "GOV-03"
      applies: true
      required_fields_satisfied: true
      verification_rule_refs:
        - "Applicability matrix exists for initiative version"
      evidence_links:
        - "<matrix snapshot>"
      status: "PASS|WARN|FAIL|WAIVED"
    - standard_id: "GOV-05"
      applies: true
      required_fields_satisfied: true
      verification_rule_refs:
        - "Each PASS/COND has evidence link"
      evidence_links:
        - "<evidence index>"
      status: "PASS|WARN|FAIL|WAIVED"

  approval_and_exceptions:
    is_key_control_eligible: "<true only for low tier + narrow scope>"
    waiver_required: "<true|false>"
    waiver_reference: "<required if waiver_required=true>"
```

**Standards completion checklist**
- `GOV-01` / `GOV-10`: roles, guidance, and training paths documented for teams.
- `GOV-02` / `GOV-12`: catalog versioned and periodically reviewed.
- `GOV-03` / `GOV-11`: checkpoints and automation integrated into delivery.
- `GOV-04` / `GOV-08`: exceptions controlled and escalated.
- `GOV-05` / `GOV-09`: evidence retained with traceability.
- `GOV-06` / `GOV-07`: measurement and reporting on cadence.

---

## 9) Operational considerations

- **Cadence**: align checkpoint depth with release trains; avoid duplicate reviews by sharing outcomes across dependent teams.
- **Tooling health**: monitor broken evidence links and failed automation jobs as first-class incidents.
- **Change management**: when standards versions bump, trigger re-evaluation rules and communicate grace windows.
- **Capacity**: staff governance reviewers proportionally to portfolio criticality spikes (year-end freezes, launches).

---

## 10) Security & risk considerations

- **Access control**: restrict waiver approval paths; separate maker/checker where policy requires.
- **Integrity**: protect evidence stores from casual deletion; use WORM or legal hold where required.
- **Sensitive content**: redact customer data from evidence packs; use summaries with pointers to controlled stores.
- **Abuse cases**: detect “NA spam” or unjustified down-scoping; sample audits on random initiatives (`GOV-12`).

---

## 11) Compliance notes / exceptions

- Regulatory inquiries should map directly from control statements to evidence artifacts via the traceability index (`GOV-09`).
- Temporary non-compliance requires an approved waiver with compensating controls and dated remediation (`GOV-04`, `GOV-08`).
- If tooling cannot yet automate a standard, document manual verification steps and acceptance criteria until automation lands (`GOV-11`).

---

## 12) Reference implementation (optional)

- TBD (sample initiative registration YAML + sample applicability matrix export + dashboard mock for executive demo)
