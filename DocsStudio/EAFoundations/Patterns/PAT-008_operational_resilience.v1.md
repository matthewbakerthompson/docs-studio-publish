# PAT-008 — Operational Resilience & Observability Pattern (v1)

This is a **reference pattern** for making critical services resilient and operable at enterprise scale. It covers service tiering, the observability baseline (metrics, logs, traces, SLOs), alerting hygiene, incident response and communications, backup/restore and disaster recovery drills, and living operational documentation that teams can execute under stress.

---

## Pattern metadata

- **Pattern ID**: `PAT-008`  
- **Name**: Operational Resilience & Observability Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / SRE / Platform  
- **Primary domain**: Operability Reliability & Lifecycle  
- **TOGAF domain**: Technology Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Services reach production with uneven monitoring: noisy alerts, missing golden signals, no owner on-call, undocumented dependencies, and runbooks that were never tested. Incidents stretch because engineers cannot tell user impact from internal noise, and recovery steps are improvised—lengthening outages and eroding customer trust.

**Outcome**
- A declared service tier with explicit SLOs and error budgets, an observability stack that answers “what broke, for whom, and why” quickly, alert routes to accountable on-call rotations, a rehearsed incident response path (including comms and post-incident learning), and recovery procedures validated by game days or table-top exercises.

---

## 2) When to use / when not to use

**Use this pattern when**
- You are launching or materially changing a customer-facing or revenue-impacting service.  
- You are promoting a system to a higher criticality tier or onboarding it to centralized on-call.  
- You are consolidating monitoring after a migration (e.g., datacenter to cloud) and need a consistent baseline.

**Do not use this pattern when**
- The artifact is a one-off research spike with no production SLA (still follow minimal logging for security, but full tiering may be waived explicitly).  
- Observability is owned entirely by a shared platform that already certifies the workload pattern—in that case reference the platform’s validated blueprint and only document deltas.

**Applicability rules (lightweight)**
- If `systems.service_tier` is Tier 1 or Tier 2 (or equivalent), this pattern’s verification checklist is expected before production promotion.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- `OPS-01` — Critical services must declare a service tier and ownership for operations  
- `OPS-02` — Production workloads must expose health and readiness signals suitable for automation  
- `OPS-03` — Golden signals (latency, traffic, errors, saturation) must be monitored for tiered services  
- `OPS-04` — Logs must be structured, correlated, and retained per classification policy  
- `OPS-05` — Distributed tracing must be implemented for request-serving tier 1/2 services  
- `OPS-06` — SLOs and error budgets must be defined and reviewed for tier 1/2 services  
- `OPS-07` — Alert policies must be owned, documented, and tuned to minimize false positives  
- `OPS-08` — On-call rotations and escalation paths must exist for in-scope production systems  
- `OPS-09` — Incident response playbooks must exist and be exercised periodically  
- `OPS-10` — Backup, restore, and disaster recovery objectives must be stated and tested  
- `OPS-11` — Change and release practices must support safe rollback for critical services  
- `OPS-12` — Operational documentation (dependencies, limits, dashboards) must be kept current  

**Derived from principles (IDs)**
- `SRO-01` — Make operability a first-class concern in design  
- `SRO-02` — Expect failure and design for recovery  
- `SRO-03` — Prefer measurable outcomes over activity metrics  
- `SRO-04` — Prefer automation over manual intervention  

---

## 4) Architecture (high-level design)

**Core components**
- **Service**: the workload emitting telemetry from code and runtime (sidecars/agents as needed).  
- **Metrics store**: time-series backend for SLIs, SLO burn alerts, and capacity signals.  
- **Log pipeline**: structured logs with `trace_id` / `span_id` / `correlation_id`, redaction, and retention tiers.  
- **Trace backend**: distributed tracing for cross-service latency diagnosis.  
- **Alerting & notification**: alert rules with routing to on-call, severity model, and deduplication/grouping.  
- **Incident management**: ticketing or incident workflow tool integrated with chat for comms and timeline.

**Mermaid (observability stack — demo context)**

```mermaid
flowchart LR
  subgraph Workload
    SVC[Service / APIs]
  end

  subgraph Telemetry
    M[Metrics / SLIs]
    L[Structured Logs]
    T[Distributed Traces]
  end

  subgraph Operations
    A[Alerting / On-call]
    I[Incident Management]
    RB[Runbooks / Dashboards]
  end

  SVC -->|scrape / push| M
  SVC -->|agent / forwarder| L
  SVC -->|OTel exporter| T

  M --> A
  L --> A
  T --> A

  A -->|page / ticket| I
  RB --> I
  RB --> A
```

**Mermaid (incident response flow — sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant Mon as Monitoring / Alerting
  participant OC as On-call Engineer
  participant IM as Incident Commander / IM Tool
  participant Svc as Service Team
  participant Cust as Customer Comms (status page)

  Mon->>OC: Fire alert (severity, SLO burn, or synthetic failure)
  OC->>IM: Open incident + set severity + assign roles
  IM->>Svc: Notify owning team + stakeholders
  OC->>Svc: Triage using dashboards / logs / traces
  Svc-->>OC: Hypothesis + mitigation (rollback / feature flag / scale)
  OC->>IM: Update timeline + customer impact statement
  IM->>Cust: Post status update (initial + steady + resolved)
  Note over OC,Cust: Post-incident: blameless review, action items, error budget review
  IM-->>Mon: Tune alerts / SLO thresholds if needed
```

**Data flows**
- Service → metrics/logs/traces collectors → backends → dashboards and alert rules.  
- Alert → on-call → incident record → remediation actions logged with timestamps and links to graphs.  
- Post-incident → action items tracked to completion; SLO/error budget review in service review.

**Key decisions**
- **Decision**: Adopt OpenTelemetry for traces and (where practical) metrics to avoid vendor lock-in at the instrumentation layer.  
  - **Rationale**: Consistent context propagation and easier migration between observability vendors.  
  - **Trade-offs**: Requires library upgrades and training; some legacy stacks need bridges.  
- **Decision**: Tie alert severity to customer impact and SLO burn, not only infrastructure CPU.  
  - **Rationale**: Reduces alert fatigue and aligns response to actual harm.  
  - **Trade-offs**: Requires good SLI definitions and occasional recalibration after architecture changes.

---

## 5) Pattern steps (how to implement)

1. **Declare tier, ownership, and SLOs**  
   - Assign tier (e.g., 1–3), name technical and business owners, and document SLOs with SLIs and measurement windows (`OPS-06`).  
   - Set error budget policy: what happens when budget is exhausted (feature freeze, reliability sprint).

2. **Instrument golden signals and health**  
   - Expose `/health` and `/ready` meaningful to dependencies (`OPS-02`, `OPS-03`).  
   - Capture RED/USE style metrics appropriate to the workload (request rate, latency percentiles, errors, saturation).

3. **Standardize logs and traces**  
   - Structured JSON logs with stable field names; inject trace context (`OPS-04`, `OPS-05`).  
   - Define sampling for high-volume services with documented tail-sampling for errors.

4. **Build dashboards and SLO monitors**  
   - One-click “service overview” dashboard: SLO, dependencies, deployments, error budget burn (`OPS-03`, `OPS-06`).  
   - Synthetic checks for user-critical journeys where applicable.

5. **Configure alerting and on-call**  
   - Route pages to a named rotation; include backup escalation (`OPS-07`, `OPS-08`).  
   - Add runbook links directly on alerts; require multi-window burn alerts for SLOs to reduce flapping.

6. **Prepare incident response**  
   - Lightweight severity matrix, comms templates, and roles (incident commander, scribe, customer liaison) (`OPS-09`).  
   - Integrate with incident tool for timeline and post-incident review.

7. **Validate recovery**  
   - Document RTO/RPO; run restore test or failover drill on a schedule (`OPS-10`).  
   - Document rollback and feature-flag kill switches (`OPS-11`).

8. **Keep operational docs current**  
   - Dependency map, rate limits, known sharp edges, and “first 15 minutes” triage checklist (`OPS-12`).

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Service tier and owning team in the system catalog.  
- Health/readiness endpoints for orchestrated workloads.  
- Centralized log shipping with retention class aligned to data handled.  
- On-call routing for tier 1/2 production.  
- Incident command channel and severity rubric documented.

**Recommended**
- Automated canaries after deploy; automatic rollback on SLO regression where safe.  
- Error budget reporting in monthly service review.  
- Game days twice yearly for tier 1 services.

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**
- `service_tier`, `service_owner`, `oncall_rotation_id`.  
- SLO definitions: SLI query, target, window.  
- Dashboard URL(s), alert policy IDs, synthetic check IDs (if any).  
- Runbook URLs linked from alerts.  
- Last backup/restore or failover drill date and outcome.

**Verification rules (suggested)**
- **Tier 1/2**: Must have traces on primary request path, SLO monitors, and paging alerts wired to a live rotation.  
- **Logs**: Spot-check presence of `correlation_id` or trace IDs on sampled requests.  
- **Incidents**: Random audit of last three incidents for timeline quality and linked dashboards.  
- **DR**: If RPO < 24h, require evidence of successful restore within policy.

**Evidence**
- Exported (sanitized) dashboard JSON or link, alert rule export, drill report PDF, post-incident review links.

---

## 8) Team implementation template (copy/paste)

Use this template to capture implementation-specific metadata and connect each applicable standard to proof.

```yaml
pattern_application:
  pattern_id: PAT-008
  implementation_name: "<service name>"
  change_reference: "<ticket/epic/cr-id>"
  implementation_owner_org_id: "<ORG-ID>"
  implementation_owner_contact: "<team alias>"

  tiering:
    service_tier: "<1|2|3>"
    business_owner: "<name or group>"
    technical_owner: "<name or group>"

  slos:
    - name: "<availability|latency|success rate>"
      sli_query_ref: "<link or id>"
      target: "<e.g., 99.9% monthly>"
      window: "<28d rolling|calendar month>"

  observability:
    metrics_platform: "<required>"
    logs_platform: "<required>"
    traces_platform: "<required for tier 1/2>"
    service_dashboard_url: "<required>"
    deployment_annotation: true

  alerting:
    oncall_rotation_id: "<required for tier 1/2>"
    alert_policies:
      - id: "<alert policy>"
        runbook_url: "<required>"
    noise_review_cadence: "monthly"

  incidents:
    im_tool_project: "<required>"
    status_page_component: "<if customer facing>"
    last_tabletop_date: "<iso date>"

  resilience:
    rto_rpo: "<documented>"
    last_restore_drill_date: "<iso date>"
    rollback_mechanism: "<blue/green|canary|flag|other>"

  standards_assertions:
    - standard_id: "OPS-06"
      applies: true
      required_fields_satisfied: true
      verification_rule_refs:
        - "SLO monitors attached to dashboards"
      evidence_links:
        - "<dashboard + SLO panel>"
      status: "PASS|WARN|FAIL|WAIVED"
    - standard_id: "OPS-09"
      applies: true
      required_fields_satisfied: true
      verification_rule_refs:
        - "Playbook link on incident template"
      evidence_links:
        - "<incident response doc>"
      status: "PASS|WARN|FAIL|WAIVED"

  approval_and_exceptions:
    waiver_required: false
    waiver_reference: "<required if waiver_required=true>"
```

**Standards completion checklist**
- `OPS-01`–`OPS-03`: Tier, health, golden metrics in place.  
- `OPS-04`–`OPS-05`: Logs and traces with shared correlation.  
- `OPS-06`–`OPS-08`: SLOs, tuned alerts, on-call ownership.  
- `OPS-09`–`OPS-12`: Playbooks, tested recovery, safe change paths, current ops docs.

---

## 9) Operational considerations

- **Toil budget**: allocate time each sprint for alert tuning and dashboard debt—unowned dashboards rot quickly.  
- **Vendor incidents**: if observability SaaS is impaired, have a minimal fallback (e.g., local retention buffer, alternate region).  
- **Cost**: review high-cardinality metrics and log volumes; use sampling and aggregation deliberately, not by accident.  
- **Ownership churn**: runbook and on-call handover checklist when teams reorganize.

---

## 10) Security & risk considerations

- **Log content**: avoid PII in debug logs; use field-level redaction in the pipeline.  
- **Access to telemetry**: treat dashboards and trace UIs as sensitive— they can leak customer behavior; enforce RBAC and SSO.  
- **Alert channels**: protect webhook secrets; validate sources to prevent spoofed pages.  
- **Incident data**: classify incident tickets; restrict customer-identifying details in public status posts.

---

## 11) Compliance notes / exceptions

- Regulated workloads may require longer log retention and immutability—document the retention bucket and legal hold process.  
- If a startup path cannot meet full tracing on day one, record a time-bound waiver with explicit milestone to adopt `OPS-05`, approved by EA/SRE.

---

## 12) Reference implementation (optional)

- Demo: small three-service mesh with OTel, pre-built Grafana boards for RED metrics, SLO burn alerts, PagerDuty routing, and a scripted incident timeline in the IM tool (repository TBD).
