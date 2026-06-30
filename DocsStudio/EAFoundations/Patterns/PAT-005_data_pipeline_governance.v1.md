# PAT-005 — Data Pipeline Governance Pattern (v1)

This is a **reference pattern** for building a governed data pipeline that extracts data from operational systems, transforms it for analytical use, and loads it into an analytical store with proper lineage, classification propagation, workload isolation, quality validation, and retention controls.

---

## Pattern metadata

- **Pattern ID**: `PAT-005`  
- **Name**: Data Pipeline Governance Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: Data Governance / Data Engineering  
- **Primary domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Teams extract data from operational systems for reporting, analytics, or machine learning through ad-hoc scripts, direct database queries against production, or untracked replication jobs. This creates uncontrolled data movement, query load on operational systems, broken lineage chains, classification gaps (regulated data landing in unprotected analytical stores), and data quality issues that are discovered by consumers long after ingestion.

**Outcome**
- A governed, observable data pipeline with clear ownership, documented lineage from source to target, classification carried forward from the operational system, workload isolation (analytical queries never hit production), data quality validation gates, and retention/disposal aligned to policy.

---

## 2) When to use / when not to use

**Use this pattern when**
- You need to move data from an operational system to a data warehouse, data lake, or analytical store.
- You are building a reporting or analytics pipeline that consumes production data.
- You are creating a derived dataset (aggregation, enrichment, feature engineering) for downstream consumers.

**Do not use this pattern when**
- The integration is real-time system-to-system (use PAT-001 for API or PAT-002 for event streaming).
- The data movement is a one-time migration, not an ongoing pipeline.
- The analytical workload can be served by a read replica without transformation (simpler; still requires workload isolation evidence).

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- `DATA-01` — Data ownership and stewardship must be defined
- `DATA-02` — Data must be classified and handled appropriately
- `DATA-03` — Authoritative sources of data must be identified
- `DATA-04` — Data movement must be intentional and documented
- `DATA-05` — Data duplication must be minimized and understood
- `DATA-07` — Data access must be controlled and appropriate
- `DATA-08` — Data retention and disposal must be managed
- `DATA-09` — Analytical and operational data uses must be delineated
- `DATA-10` — Data lineage and traceability must be supported where required
- `DATA-11` — Data quality expectations should be defined for critical datasets
- `OPS-02` — Critical systems must have monitoring, alerting, and log retention
- `OPS-05` — Operational changes must be automated and traceable
- `SEC-06` — Data leakage prevention controls must exist for regulated flows
- `SEC-11` — Regulated data should not be used in non-production without controls
- `PLAT-04` — Sensitive data stores must use encryption at rest

**Derived from principles (IDs)**
- `DEA-01` — Treat data as a shared enterprise asset
- `DEA-02` — Ensure data is understandable, discoverable, and traceable
- `DEA-03` — Align data design with sensitivity and risk
- `DEA-04` — Design for responsible data use over time
- `SRO-01` — Design for sustainable scale
- `SRO-04` — Prefer automation over manual intervention

---

## 4) Architecture (high-level design)

**Core components**
- **Operational Source**: the production system / database being extracted from
- **Extraction Layer**: CDC, scheduled queries, or export jobs that read from the source
- **Staging / Landing Zone**: intermediate storage where raw data lands before transformation
- **Transformation Layer**: data processing that reshapes, enriches, and validates data
- **Quality Gate**: automated checks that validate data before promotion to the target
- **Analytical Target**: the data warehouse, data lake zone, or feature store
- **Lineage / Catalog**: metadata system tracking data flow from source to target
- **Monitoring**: pipeline health, freshness, row counts, and failure alerting

**Mermaid (pipeline architecture)**

```mermaid
flowchart LR
  Source[(Operational Source DB)] -->|Extract: CDC / scheduled query| Staging[(Staging / Landing Zone)]
  Staging -->|Transform + Validate| Transform[Transformation Layer]
  Transform -->|Quality gate pass| Target[(Analytical Store)]
  Transform -->|Quality gate fail| Quarantine[(Quarantine / Alert)]

  Source -.->|Classification label| Staging
  Staging -.->|Classification propagated| Target

  Target -->|Consumed by| Consumers[Reports / Dashboards / ML]
  
  Source -->|Lineage event| Catalog[(Data Catalog / Lineage)]
  Transform -->|Lineage event| Catalog
  Target -->|Lineage event| Catalog

  Transform -->|Pipeline metrics| Monitoring[(Monitoring / Alerting)]
```

**Mermaid (pipeline execution sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant S as Operational Source
  participant E as Extraction Job
  participant L as Staging / Landing
  participant T as Transformation
  participant Q as Quality Gate
  participant A as Analytical Store
  participant C as Data Catalog
  participant M as Monitoring

  E->>S: Extract (CDC / query / export)
  S-->>E: Raw data
  E->>L: Write to staging (encrypted, classified)
  E->>C: Record lineage (source → staging)
  E->>M: Log extraction metrics (rows, duration)

  T->>L: Read from staging
  T->>T: Apply transformations (reshape, enrich, mask)
  T->>Q: Run quality checks (completeness, schema, ranges)
  
  alt Quality checks pass
    Q->>A: Promote to analytical store
    Q->>C: Record lineage (staging → target)
    Q->>M: Log success metrics
  else Quality checks fail
    Q->>M: Alert on quality failure
    Q->>Q: Quarantine or halt pipeline
  end

  Note over S,A: Classification propagates from source through every layer
```

**Mermaid (classification propagation)**

```mermaid
flowchart TD
  SourceClass[Source Classification: Confidential + PII] --> Extract[Extraction Layer]
  Extract -->|Inherits classification| Landing[Landing Zone: Confidential + PII]
  Landing -->|Masking applied| Transform[Transformation]
  
  Transform --> Branch{Output classification?}
  Branch -->|PII retained| TargetA[Target A: Confidential + PII — Full controls]
  Branch -->|PII masked/removed| TargetB[Target B: Internal — Reduced controls]
  
  TargetA -->|Access: restricted roles| AccessA[Role-based access: Data Analysts with PII clearance]
  TargetB -->|Access: standard roles| AccessB[Role-based access: General analysts]
```

**Key decisions**
- **Decision**: Never run analytical queries directly against the operational database.
  - **Rationale**: Analytical workloads (large scans, aggregations, joins) can degrade operational performance and cause outages. Workload isolation is a non-negotiable design constraint.
  - **Trade-offs**: Introduces latency between operational events and analytical availability. Acceptable for the vast majority of reporting/analytics use cases.

- **Decision**: Data classification must propagate from source through every layer of the pipeline.
  - **Rationale**: If the source data is classified as Confidential with PII, the staging zone, transformations, and target store must all maintain appropriate controls. Classification cannot be "forgotten" in transit.
  - **Trade-offs**: Requires the pipeline to carry classification metadata and enforce it at each layer.

---

## 5) Pattern steps (how to implement)

1. **Define the pipeline scope and ownership**
   - Identify the source system, data elements to extract, target store, and business purpose
   - Assign pipeline ownership (who maintains it, who is the data steward for the output)

2. **Establish extraction approach**
   - Choose extraction method: change data capture (CDC), scheduled query, or file export
   - Ensure extraction does not degrade the operational system (use read replicas, off-peak scheduling, or CDC)
   - Document extraction frequency and expected data volume

3. **Configure the staging / landing zone**
   - Land raw data in an intermediate zone (encrypted at rest, access-controlled)
   - Propagate classification labels from the source
   - Retain raw data only long enough for transformation and debugging

4. **Build transformations**
   - Reshape, enrich, aggregate as needed for the analytical use case
   - Apply masking/tokenization for regulated fields if the target has broader access
   - All transformations should be code (SQL, dbt, Spark, etc.) in version control — not manual

5. **Implement quality gates**
   - Define expectations: schema conformance, completeness (null rates), range/value checks, row count thresholds
   - Quality checks run automatically before data is promoted to the target
   - Failures quarantine the batch and alert the pipeline owner

6. **Load to analytical target**
   - Write validated data to the target store (warehouse table, lake zone, feature store)
   - Maintain access controls aligned to the output classification
   - Encryption at rest for all targets containing regulated data

7. **Register lineage**
   - Record the data flow in the data catalog: source system → extraction → staging → transformation → target
   - Include pipeline job reference, schedule, and ownership

8. **Set up monitoring and alerting**
   - Pipeline health: success/failure, duration, row counts
   - Freshness: alert when data hasn't been updated within expected SLA
   - Quality metrics: track quality gate pass/fail rates over time

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Workload isolation: analytical extraction must not query production directly (use CDC, read replica, or export)
- Classification propagation: target store classified at least as strictly as the source
- Encryption at rest on all stores containing regulated data
- Transformations in version control (SQL/code, not manual)
- Quality gate before promotion to the target
- Lineage documented (source → target, including intermediate steps)
- Retention/disposal policy on the target dataset

**Recommended**
- CDC or incremental extraction over full-table scans
- Automated masking/tokenization for regulated fields in broadly-accessible targets
- dbt or equivalent for transformation orchestration and testing
- Data freshness SLO (e.g., "dashboard data is no more than 4 hours stale")

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**
- Source system and dataset(s) extracted
- Target store and dataset(s) produced
- Pipeline ownership (owner, steward)
- Classification of source and target
- Lineage reference (catalog entry or documentation)
- Quality expectations defined
- Retention/disposal policy for target datasets

**Verification rules (suggested)**
- Operational source is not directly queried by analytical consumers
- Classification on target is at least as strict as source
- Encryption at rest enabled on all target stores
- Quality gate exists and has been executed
- Lineage is documented and discoverable
- Retention policy exists for regulated target datasets

**Evidence**
- Pipeline code repository link
- Data catalog / lineage entry
- Quality gate configuration and recent results
- Classification labels on source and target stores
- Monitoring dashboard link

---

## 8) Operational considerations

- **Freshness monitoring**: alert when pipeline hasn't completed within expected SLA (consumers shouldn't have to discover stale data themselves)
- **Failure handling**: failed batches should be retried with idempotent writes; persistent failures alert the owner
- **Schema evolution**: source schema changes should be detected and communicated before they break the pipeline
- **Capacity**: monitor extraction impact on the source system; scale staging/compute for growing data volumes
- **Cost**: track compute and storage costs; archive or drop unused derived datasets

---

## 9) Security & risk considerations

- **Classification inheritance**: data that is Confidential at the source is Confidential at the target unless explicitly declassified through masking/anonymization
- **Access control**: target store access must be scoped to the intended consumers; broader access requires classification review
- **Non-production data**: if pipeline outputs are used in dev/test, regulated fields must be masked or synthetic (SEC-11)
- **Secrets management**: pipeline credentials (database passwords, API tokens) must not be in source code; use secret store
- **Audit trail**: extraction and transformation jobs should produce audit logs sufficient for data lineage inquiries

---

## 10) Compliance notes / exceptions

- Existing ad-hoc extraction scripts should be migrated to this pattern on a prioritized basis, starting with pipelines that move regulated data.
- If the operational source cannot support CDC or read replicas, direct extraction is acceptable with documented off-peak scheduling and monitoring of source impact.

---

## 11) Pipeline template — dbt/SQL skeleton

```sql
-- Example: dbt model for a governed analytical pipeline stage
-- This template demonstrates the pattern's key principles in a SQL-based pipeline

-- ============================================================
-- Source extraction (staging model)
-- References the operational source via a defined source, not direct connection
-- ============================================================

-- models/staging/stg_customers.sql
WITH source AS (
    SELECT * FROM {{ source('operational_crm', 'customers') }}
),

classified AS (
    SELECT
        customer_id,
        full_name,
        email,
        
        -- Classification propagation: mask PII for downstream consumers
        -- who don't have PII access clearance
        {{ mask_pii('full_name') }}  AS full_name_masked,
        {{ mask_pii('email') }}      AS email_masked,
        
        account_status,
        created_at,
        updated_at,
        
        -- Lineage metadata
        CURRENT_TIMESTAMP           AS _extracted_at,
        '{{ invocation_id }}'       AS _pipeline_run_id
    FROM source
    WHERE updated_at > '{{ var("incremental_start") }}'
)

SELECT * FROM classified


-- ============================================================
-- Quality gate (dbt test examples in schema.yml)
-- ============================================================

/*
models:
  - name: stg_customers
    description: "Staged customer records from CRM (Confidential + PII)"
    meta:
      classification: confidential
      pii: true
      owner: data-engineering
      source_system: operational_crm
    columns:
      - name: customer_id
        tests:
          - not_null
          - unique
      - name: email
        tests:
          - not_null
      - name: account_status
        tests:
          - accepted_values:
              values: ['active', 'suspended', 'closed']
    tests:
      - row_count_anomaly:
          warn_deviation_percent: 20
          error_deviation_percent: 50
*/
```
