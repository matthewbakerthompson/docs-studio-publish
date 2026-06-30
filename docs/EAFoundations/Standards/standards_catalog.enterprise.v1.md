# Enterprise Standards Catalog (v1 — reasonable baseline)

This catalog defines a **reasonable, thorough, semi-lightweight** enterprise baseline of standards across all architecture domains. It is intentionally **not** an attempt to translate every control in NIST/ISO into internal standards.

Practically, “reasonable” means:
- **Coverage across domains** (teams can find the relevant standards quickly)
- **A manageable count per domain** (roughly 6–12, not hundreds)
- **A smaller gating subset** (roughly 12–20 “fast path gate” standards that truly route work to permitting when failed)

It builds on the v1 starter sets for **Data** and **Application** and expands into **Integration**, **Operability**, **Platform**, **Security**, **Vendor**, and **Governance**.

**How to read this**
- Each standard includes:
  - **Derived from principles** (principle IDs in `docs/standards/standards_principles.md`)
  - **Where derived (references)** as **reference IDs** from `docs/standards/governance_references.v1.csv`
- Reference-to-standard traceability can be maintained in `docs/standards/standard_reference_links.v1.csv` (standard → reference mapping).
- For domain-level context and cross-domain story, see `domain_narratives.v1.md`.

**Definitions**
- **Phase 1**: baseline standards used for the standards-assured fast path.
- **Fast path gate**: if applicable and **FAIL**, the change cannot proceed via fast path; it must route to permitting (or waiver).

---

## 1) Data Architecture & Information Standards (DATA-01 .. DATA-11)

The canonical definitions live in `docs/standards/standards_catalog.v1.md`. The enterprise catalog adopts their definitions and mappings; **fast-path gating classification may be tuned** as the program operationalizes.

### DATA-11 — Data quality expectations should be defined for critical datasets

- **Domain**: Data Architecture & Information
- **TOGAF domain**: Data Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- For critical datasets, data quality expectations should be defined and monitored (e.g., completeness, accuracy, timeliness) appropriate to use.

**Derived from principles**
- **DEA-02** — Make data meaning explicit and shared
- **DEA-04** — Design for responsible data use over time

**Where derived (references)**
- `ISO8000-61-2016`
- `BCBS239-P2`

**Verification / capture**
- Evidence-based: defined data quality expectations and monitoring exist for critical datasets.

---

## 2) Application Architecture Standards (APP-01 .. APP-10)

The canonical definitions live in `docs/standards/standards_catalog.v1.md`. The enterprise catalog adopts their definitions and mappings; **fast-path gating classification may be tuned** as the program operationalizes.

---

## 3) Integration & Interface Standards (INT-01 .. INT-12)

### INT-01 — Interfaces must be inventoried and owned

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- All integrations must be represented as an `interfaces.csv` record with clear ownership.

**Derived from principles**
- **BSA-04** — Align architecture to how the organization operates
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `TOGAF9.1-CH48`
- `ISO42010-2022`

**Required metadata (minimum)**
- `interfaces.interface_id` (Required)
- `interfaces.from_system` (Required)
- `interfaces.to_system` (Required)
- `interfaces.owner_org_id` (Required)
- `interfaces.status` (Required)

**Verification / capture**
- Presence checks; optional check that endpoint systems exist in `systems.csv`.

---

### INT-02 — Interfaces must declare protocol, frequency, and direction

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Interfaces must declare protocol, frequency, and direction to enable consistent analysis and governance.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **SRO-01** — Design for sustainable scale

**Where derived (references)**
- `ISO42010-2022`

**Required metadata (minimum)**
- `interfaces.protocol` (Required)
- `interfaces.frequency` (Required)
- `interfaces.direction` (Required)

**Verification / capture**
- Presence checks; values must align to enumerations.

---

### INT-03 — Interfaces carrying sensitive data must declare classification and authentication

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Interfaces must declare data classification and authentication method.
- For sensitive classifications, authentication must meet the organization’s minimum bar (e.g., no anonymous/bare basic auth for regulated data).

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries
- **DEA-03** — Align data design with sensitivity and risk

**Where derived (references)**
- `ISO27002-2022-5.12`
- `ISO27002-2022-5.15`
- `NIST800-53r5-AC-6`

**Required metadata (minimum)**
- `interfaces.data_classification` (Required)
- `interfaces.auth_method` (Required)

**Verification / capture**
- Presence checks; optional constraints based on classification.

---

### INT-04 — Interfaces must protect data in transit

- **Domain**: Integration & Interface
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Interfaces must protect the confidentiality and integrity of transmitted information commensurate with classification.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **DEA-03** — Align data design with sensitivity and risk

**Where derived (references)**
- `NIST800-53r5-SC-8`
- `NIST800-53r5-SC-13`

**Verification / capture**
- Evidence-based: approved encryption-in-transit approach documented for sensitive integrations.

---

### INT-05 — Interfaces must be designed for safe failure modes

- **Domain**: Integration & Interface
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Integrations must fail safely (no sensitive leakage; bounded retries; no uncontrolled cascading behavior).

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-SI-11`
- `OWASP-ASVS4-V7`

**Verification / capture**
- Evidence-based: documented retry/timeout/error behavior for critical integrations.

---

### INT-06 — Integrations must be observable

- **Domain**: Integration & Interface
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Integrations must provide sufficient logging and monitoring to detect failures and support troubleshooting.
- For high-impact integrations, alerting must be in place to notify appropriate support teams.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRO-02** — Expect failure and design for recovery

**Where derived (references)**
- `NIST800-92`
- `NIST800-53r5-AU-2`
- `NIST800-53r5-AU-6`
- `ISO27002-2022-8.15`
- `ISO27002-2022-8.16`

**Verification / capture**
- Evidence-based: links/IDs to dashboards, log stores, alert policies.

---

### INT-07 — Interface changes must be versioned and communicated

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Interface changes must be versioned and communicated to downstream consumers.
- Breaking changes require an explicit migration plan and deprecation window.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `TOGAF9.1-CH48`
- `ISO42010-2022`

**Verification / capture**
- Evidence-based: versioning/deprecation plan exists for breaking changes.

---

### INT-08 — Interfaces must have an explicit contract (schema/format) appropriate to the protocol

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Interfaces must have an explicit contract (schema/format) that is discoverable by intended consumers.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `ISO11179-31-2023`
- `ISO42010-2022`

**Verification / capture**
- Evidence-based: contract reference exists (e.g., OpenAPI spec, file layout, message schema).

---

### INT-09 — Interfaces must minimize data exposure

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Interfaces must avoid transmitting or exposing data beyond what is required for the business purpose.

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries
- **DEA-03** — Align data design with sensitivity and risk

**Where derived (references)**
- `NIST800-53r5-AC-6`
- `ISO27002-2022-5.12`

**Verification / capture**
- Evidence-based: field-level justification exists for sensitive payloads (where applicable).

---

### INT-10 — Critical interfaces should define throughput and protection expectations

- **Domain**: Integration & Interface
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical interfaces should define throughput/latency expectations and implement protective controls (e.g., throttling, quotas) where needed.

**Derived from principles**
- **SRO-01** — Design for sustainable scale
- **SRO-02** — Expect failure and design for recovery

**Where derived (references)**
- `ISO42010-2022`

**Verification / capture**
- Evidence-based: interface performance expectations documented for critical integrations.

---

### INT-11 — Interfaces should support safe retry and idempotency where appropriate

- **Domain**: Integration & Interface
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Interfaces should support safe retry behavior and idempotency where repeated requests are possible.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery

**Where derived (references)**
- `OWASP-ASVS4-V7`

**Verification / capture**
- Evidence-based: documented retry/idempotency strategy for critical interfaces.

---

### INT-12 — Interfaces must be reviewed and retired intentionally

- **Domain**: Integration & Interface
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Interfaces must have lifecycle status and be reviewed periodically; unused interfaces should be retired.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **DEA-04** — Design for responsible data use over time

**Where derived (references)**
- `TOGAF9.1-CH48`
- `ISO19770-1-2017`

**Required metadata (minimum)**
- `interfaces.status` (Required)
- `interfaces.last_reviewed` (Recommended)

**Verification / capture**
- Presence check for status; freshness checks for stale reviews.

---

## 4) Operability, Reliability & Lifecycle Standards (OPS-01 .. OPS-12)

### OPS-01 — Critical systems must have service tiering and operational ownership

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Critical systems must declare service tiering and ownership to ensure predictable support and escalation.

**Derived from principles**
- **BSA-04** — Align architecture to how the organization operates
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `TOGAF9.1-CH48`
- `INTERNAL-INTAKE-STANDARDS`

**Required metadata (minimum)**
- `systems.service_tier` (Required for critical systems)
- `systems.owner_org_id` (Required)
- `systems.criticality` (Required)

**Verification / capture**
- Presence checks; enforce for `criticality` above threshold.

---

### OPS-02 — Critical systems must have monitoring, alerting, and log retention

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Monitoring and alerting must exist for critical systems; logs must support incident response and audit.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-92`
- `NIST800-53r5-AU-2`
- `NIST800-53r5-AU-6`
- `ISO27002-2022-8.15`
- `ISO27002-2022-8.16`

**Verification / capture**
- Evidence-based: monitoring/alerting/log retention artifacts exist for critical systems.

---

### OPS-03 — Critical systems must have incident response readiness

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical systems must have incident response procedures/runbooks and defined escalation.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-IR-4`
- `NIST800-53r5-IR-8`

**Verification / capture**
- Evidence-based: runbook/IR plan reference exists and is reviewed periodically.

---

### OPS-04 — Critical systems must meet recovery expectations (BC/DR)

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Recovery expectations must be defined and tested for critical systems.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRO-01** — Design for sustainable scale

**Where derived (references)**
- `NIST800-53r5-CP-2`
- `NIST800-53r5-CP-4`
- `ISO27002-2022-8.13`

**Verification / capture**
- Evidence-based: DR plan exists; tests performed at defined cadence for critical tiers.

---

### OPS-05 — Operational changes must be automated and traceable

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Operational changes (deployments, config changes) must be traceable and preferably automated for critical services.

**Derived from principles**
- **SRO-04** — Prefer automation over manual intervention
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-SA-10`
- `ISO27002-2022-8.9`

**Verification / capture**
- Evidence-based: CI/CD or change tracking exists; approvals recorded where required.

---

### OPS-06 — Compliance verification must be continuous for critical assets

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical assets should be subject to continuous compliance checks for high-impact controls.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-CA-7`

**Verification / capture**
- Evidence-based: continuous monitoring signals exist (or roadmap committed).

---

### OPS-07 — Critical systems should define SLOs and escalation expectations

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical systems should define service-level objectives (SLOs) and escalation expectations.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-CA-7`

**Verification / capture**
- Evidence-based: SLOs and escalation paths exist for critical tiers.

---

### OPS-08 — Capacity and performance expectations should be considered for critical systems

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical systems should document expected growth and capacity/performance considerations.

**Derived from principles**
- **SRO-01** — Design for sustainable scale

**Where derived (references)**
- `TOGAF9.1-CH48`

**Verification / capture**
- Evidence-based: capacity assumptions documented for critical systems.

---

### OPS-09 — Dependency and supplier monitoring should be defined for critical services

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical services should define monitoring expectations for key internal and external dependencies.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO27002-2022-5.22`
- `NIST800-53r5-SA-9`

**Verification / capture**
- Evidence-based: dependency monitoring plan exists for critical services.

---

### OPS-10 — Post-incident reviews should be performed for high-impact incidents

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- High-impact incidents should have post-incident review artifacts to improve reliability and reduce recurrence.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-IR-4`

**Verification / capture**
- Evidence-based: post-incident review record exists for high-impact incidents.

---

### OPS-11 — Release and operational change procedures should support safe rollback

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Releases and operational changes should support safe rollback and controlled change practices for critical systems.

**Derived from principles**
- **SRO-04** — Prefer automation over manual intervention
- **SRO-02** — Expect failure and design for recovery

**Where derived (references)**
- `NIST800-53r5-CM-3`
- `NIST800-53r5-SA-10`

**Verification / capture**
- Evidence-based: rollback strategy exists for critical services.

---

### OPS-12 — Operational documentation should be discoverable for critical services

- **Domain**: Operability, Reliability & Lifecycle
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Critical services should have discoverable operational documentation (runbooks, escalation, dependency notes).

**Derived from principles**
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-IR-8`
- `NIST800-53r5-CP-2`

**Verification / capture**
- Evidence-based: runbook references exist and are current for critical services.

---

## 5) Platform, Infrastructure & Hosting Standards (PLAT-01 .. PLAT-12)

### PLAT-01 — Hosting model and provider must be declared for systems

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Systems must declare where they run and who provides hosting/platform services.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **SRO-01** — Design for sustainable scale

**Where derived (references)**
- `TOGAF9.1-CH48`

**Required metadata (minimum)**
- `systems.hosting` (Required)
- `systems.provider` (Required)

**Verification / capture**
- Presence checks; enforce on all active systems.

---

### PLAT-02 — Platform dependencies must be explicit

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Systems must declare critical platform services they depend on.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO42010-2022`
- `NIST800-53r5-PL-2`

**Required metadata (minimum)**
- `systems.platform_service_dependencies` (Recommended)

**Verification / capture**
- Presence check for critical tiers; evidence-based for “platform services” where needed.

---

### PLAT-03 — Configuration management must be used for platform components

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Platform configuration must be managed and reviewed to prevent drift and insecure defaults.

**Derived from principles**
- **SRO-04** — Prefer automation over manual intervention
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `ISO27002-2022-8.9`
- `NIST800-53r5-CM-6`

**Verification / capture**
- Evidence-based: configuration management approach exists (e.g., IaC + review).

---

### PLAT-04 — Sensitive data stores must use encryption at rest

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Data stores handling regulated/sensitive data must use encryption at rest.

**Derived from principles**
- **DEA-03** — Align data design with sensitivity and risk
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-SC-28`
- `NIST800-53r5-SC-13`

**Verification / capture**
- Evidence-based: storage encryption is enabled for regulated classifications.

---

### PLAT-05 — Backup and restore must be implemented for critical tiers

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Critical tiers must have backup and restore controls appropriate to RTO/RPO expectations.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **DEA-04** — Design for responsible data use over time

**Where derived (references)**
- `ISO27002-2022-8.13`
- `NIST800-53r5-CP-2`

**Verification / capture**
- Evidence-based: backup policy + restore testing evidence exists for critical tiers.

---

### PLAT-06 — Vulnerability monitoring and remediation expectations must exist

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Platform components should be subject to vulnerability scanning and remediation SLAs.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-RA-5`

**Verification / capture**
- Evidence-based: scanning coverage + remediation performance tracking.

---

### PLAT-07 — Environment separation must be maintained for critical systems

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Production environments must be logically separated from non-production for critical systems.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-02** — Expect failure and design for recovery

**Where derived (references)**
- `NIST800-53r5-CM-6`

**Verification / capture**
- Evidence-based: environment separation approach documented for critical systems.

---

### PLAT-08 — Network boundaries and segmentation should be designed for risk

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Network boundaries and segmentation should be designed based on risk and data classification.

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-SC-7`

**Verification / capture**
- Evidence-based: network segmentation approach exists for regulated/sensitive zones.

---

### PLAT-09 — Systems should support cost allocation through tagging and ownership metadata

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Systems should support cost allocation through consistent tagging and ownership metadata.

**Derived from principles**
- **BSA-02** — Prefer enterprise value over local optimization

**Where derived (references)**
- `TOGAF9.1-CH48`

**Verification / capture**
- Evidence-based: tagging conventions applied for cost-bearing assets.

---

### PLAT-10 — Cryptographic key management must be defined for sensitive assets

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Cryptographic key management practices must be defined and followed for sensitive assets.

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-SC-13`
- `ISO27002-2022-8.24`

**Verification / capture**
- Evidence-based: key management approach exists for regulated classifications.

---

### PLAT-11 — Standard platform baselines should be used for critical services

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical services should use standard platform baselines (images/runtimes) to reduce drift and improve supportability.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `NIST800-53r5-CM-2`
- `NIST800-53r5-CM-8`

**Verification / capture**
- Evidence-based: platform baseline is documented and adopted for critical services.

---

### PLAT-12 — Patch and vulnerability remediation expectations should be defined

- **Domain**: Platform, Infrastructure & Hosting
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Patch and vulnerability remediation expectations should be defined for critical tiers.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-RA-5`
- `NIST800-53r5-CM-3`

**Verification / capture**
- Evidence-based: remediation SLAs exist and are tracked for critical tiers.

---

## 6) Security & Risk Architecture Standards (SEC-01 .. SEC-13)

### SEC-01 — Identity and authentication must be defined for access paths

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Access paths (interfaces, service entry points) must declare authentication mechanisms.

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries

**Where derived (references)**
- `ISO27002-2022-5.16`
- `NIST800-53r5-IA-5`

**Required metadata (minimum)**
- `interfaces.auth_method` (Required where applicable)

**Verification / capture**
- Presence checks; optional constraints by classification.

---

### SEC-02 — Least privilege must be enforced for privileged access

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Privileged access must be granted with least privilege and reviewed.

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries

**Where derived (references)**
- `NIST800-53r5-AC-6`
- `ISO27002-2022-5.18`

**Verification / capture**
- Evidence-based: access review cadence exists for critical assets.

---

### SEC-03 — Secrets and credentials must be managed securely

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Secrets must not be embedded in code; credentials must be managed, rotated, and protected.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-04** — Prefer automation over manual intervention

**Where derived (references)**
- `NIST800-53r5-IA-5`
- `ISO27002-2022-8.9`

**Verification / capture**
- Evidence-based: secrets management approach documented for critical tiers.

---

### SEC-04 — Vulnerability monitoring and scanning must be performed

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Systems and hosted applications should be scanned for vulnerabilities and remediated within defined response times.

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-RA-5`

**Verification / capture**
- Evidence-based: scanning coverage + remediation SLA reporting.

---

### SEC-05 — Threat modeling / risk assessment must be performed for high-impact changes

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- High-impact changes must include a documented risk assessment (and threat model where appropriate).

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable
- **BSA-03** — Make trade-offs explicit

**Where derived (references)**
- `NIST800-53r5-RA-3`

**Verification / capture**
- Evidence-based: risk assessment artifact exists for high-risk changes.

---

### SEC-06 — Data leakage prevention controls must exist for regulated data flows

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- For regulated data, appropriate DLP/egress controls must exist.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **DEA-03** — Align data design with sensitivity and risk

**Where derived (references)**
- `ISO27002-2022-8.12`

**Verification / capture**
- Evidence-based: DLP / egress policy evidence exists for regulated flows.

---

### SEC-07 — Security logging and audit trails must support investigation for critical assets

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Critical assets must produce security-relevant logs and audit trails sufficient for investigation and response.

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-AU-2`
- `NIST800-53r5-AU-6`
- `ISO27002-2022-8.15`
- `ISO27002-2022-8.16`

**Verification / capture**
- Evidence-based: security logging coverage exists for critical tiers.

---

### SEC-08 — Security testing should be performed for high-impact application changes

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Application Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- High-impact application changes should include security testing appropriate to risk (SAST/DAST/dependency scanning, etc.).

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-SA-11`
- `OWASP-ASVS4-V7`

**Verification / capture**
- Evidence-based: security test evidence exists for high-impact changes.

---

### SEC-09 — Vulnerability remediation SLAs should be defined for critical tiers

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical tiers should define vulnerability remediation SLAs aligned to severity.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-RA-5`

**Verification / capture**
- Evidence-based: remediation SLAs exist and are tracked for critical tiers.

---

### SEC-10 — Secrets must be centrally managed and rotated for critical systems

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Secrets must be centrally managed and rotated commensurate with risk for critical systems.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-04** — Prefer automation over manual intervention

**Where derived (references)**
- `NIST800-53r5-IA-5`
- `ISO27002-2022-8.9`

**Verification / capture**
- Evidence-based: secrets management approach exists for critical tiers.

---

### SEC-11 — Regulated data should not be used in non-production without controls

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Data Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Regulated data should not be used in non-production without explicit controls (masking, synthetic data, access restrictions).

**Derived from principles**
- **DEA-03** — Align data design with sensitivity and risk
- **SRD-02** — Design with least privilege and clear access boundaries

**Where derived (references)**
- `ISO27002-2022-5.12`
- `ISO27002-2022-8.12`

**Verification / capture**
- Evidence-based: non-prod data handling controls exist for regulated datasets.

---

### SEC-12 — Cryptographic key management should include lifecycle controls

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Key management should include lifecycle controls (generation, storage, rotation, revocation, access controls).

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-SC-13`
- `ISO27002-2022-8.24`

**Verification / capture**
- Evidence-based: key lifecycle controls are documented for sensitive workloads.

---

### SEC-13 — Multi-factor authentication must be used for privileged access

- **Domain**: Security & Risk Architecture
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Multi-factor authentication must be used for privileged (administrative) access paths and must be enforced where supported by the platform.

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-53r5-IA-2`

**Verification / capture**
- Evidence-based: MFA enforcement exists for privileged/admin access paths.

---

## 7) Vendor & External Dependency Standards (VEND-01 .. VEND-12)

### VEND-01 — External services must be identified and owned

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- External service dependencies must be explicitly identified and owned.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-SA-9`
- `NIST800-161r1`

**Required metadata (minimum)**
- `systems.provider` (Required where external)
- `systems.owner_org_id` (Required)

**Verification / capture**
- Presence checks; evidence-based for critical vendor dependencies.

---

### VEND-02 — Supplier agreements must include security requirements

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: HIGH

**Standard statement(s)**
- Supplier agreements must address information security requirements commensurate with risk and classification.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **BSA-01** — Architecture decisions should support business outcomes

**Where derived (references)**
- `ISO27002-2022-5.20`

**Verification / capture**
- Evidence-based: contract/security addendum reference exists for critical suppliers.

---

### VEND-03 — Supplier services must be monitored and change-managed

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Supplier services must be monitored/reviewed and changes must be managed based on criticality.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO27002-2022-5.22`
- `NIST800-53r5-SA-9`

**Verification / capture**
- Evidence-based: monitoring/review cadence defined for critical suppliers.

---

### VEND-04 — ICT supply chain risk should be managed for critical vendors

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- ICT supply chain risk should be managed for critical vendors and components.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO27002-2022-5.21`
- `NIST800-161r1`

**Verification / capture**
- Evidence-based: vendor risk tiering and controls applied.

---

### VEND-05 — Vendor offboarding / exit plans must exist for critical dependencies

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical external dependencies must include exit/offboarding plans to reduce lock-in risk.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `NIST800-161r1`

**Verification / capture**
- Evidence-based: exit/portability plan exists for critical dependencies.

---

### VEND-06 — Open-source / third-party components should be tracked for critical systems

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Technology Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical systems should track third-party components to support vulnerability response and supply chain visibility.

**Derived from principles**
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `NIST800-161r1`
- `NIST800-53r5-RA-5`

**Verification / capture**
- Evidence-based: SBOM or dependency inventory exists for critical systems.

---

### VEND-07 — Supplier relationships should be inventoried and risk-tiered

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Supplier relationships should be inventoried and risk-tiered to drive oversight requirements.

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable
- **BSA-03** — Make trade-offs explicit

**Where derived (references)**
- `ISO27002-2022-5.19`
- `NIST800-161r1`

**Verification / capture**
- Evidence-based: vendor inventory and risk tiering exist for critical suppliers.

---

### VEND-08 — Supplier service levels and support expectations should be defined for critical dependencies

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical vendor dependencies should have defined service levels, support expectations, and escalation paths.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **BSA-04** — Align architecture to how the organization operates

**Where derived (references)**
- `NIST800-53r5-SA-9`
- `ISO27002-2022-5.22`

**Verification / capture**
- Evidence-based: SLA/support artifacts exist for critical vendor dependencies.

---

### VEND-09 — Vendor data return and deletion expectations must be defined for regulated data

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Where vendors store or process regulated data, data return and deletion expectations must be defined and verifiable.

**Derived from principles**
- **DEA-04** — Design for responsible data use over time
- **SRD-01** — Address security and risk early

**Where derived (references)**
- `ISO27002-2022-8.10`
- `ISO15489-1-2016`

**Verification / capture**
- Evidence-based: contractual language or controls exist for return/deletion.

---

### VEND-10 — Vendor continuity expectations should exist for critical services

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- For critical vendor services, continuity expectations (BCP/DR posture) should be understood and documented.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-CP-2`
- `NIST800-53r5-SA-9`

**Verification / capture**
- Evidence-based: continuity posture is documented for critical vendor dependencies.

---

### VEND-11 — Subprocessors and downstream dependencies should be disclosed for critical vendors

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical vendors should disclose key subprocessors/downstream service dependencies relevant to risk.

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO27002-2022-5.19`
- `NIST800-161r1`

**Verification / capture**
- Evidence-based: subprocessor disclosures exist for critical vendors.

---

### VEND-12 — Vendor change notification expectations should exist for critical dependencies

- **Domain**: Vendor & External Dependency
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Critical vendor services should have change notification expectations (material changes, outages, security events).

**Derived from principles**
- **BSA-04** — Align architecture to how the organization operates
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `ISO27002-2022-5.22`
- `NIST800-53r5-SA-9`

**Verification / capture**
- Evidence-based: vendor change notification expectations exist for critical dependencies.

---

## 8) Governance / Risk Standards (GOV-01 .. GOV-12)

### GOV-01 — Eligible changes must undergo standards evaluation

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Eligible changes must undergo standards evaluation (automated where possible) to determine fast path vs permitting.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **BSA-04** — Align architecture to how the organization operates

**Where derived (references)**
- `TOGAF9.1-CH48`
- `INTERNAL-INTAKE-STANDARDS`

**Verification / capture**
- Evidence-based: evaluation record exists for eligible changes.

---

### GOV-02 — Permitting must be used when deviations are required

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- When gating standards fail (or deviation is required), the change must route to ARB permitting.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit

**Where derived (references)**
- `TOGAF9.1-CH48`
- `INTERNAL-ARB-PERMITTING`

**Verification / capture**
- Presence check: permit record exists when required; waiver recorded if used.

---

### GOV-03 — Waivers must be explicit, approved, and time-boxed

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 1
- **Fast path gate**: Yes
- **Default severity**: HIGH

**Standard statement(s)**
- Standards waivers must be explicit, approved by the right role, and have an expiry.

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable
- **BSA-03** — Make trade-offs explicit

**Where derived (references)**
- `INTERNAL-WAIVERS`

**Verification / capture**
- Presence check: waiver record exists for waived standards and includes approver + expiry.

---

### GOV-04 — Governance evidence must be retained for auditability

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Governance and compliance evidence must be retained for audit and learning loops.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `NIST800-53r5-AU-2`
- `NIST800-53r5-AU-6`
- `ISO15489-1-2016`

**Verification / capture**
- Evidence-based: evidence retention policy exists; evaluation artifacts are retrievable.

---

### GOV-05 — Standards and reference catalogs must be versioned and reviewed

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Standards must be versioned and reviewed on a cadence; references must remain current.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived (references)**
- `TOGAF9.1-CH23`

**Verification / capture**
- Evidence-based: review cadence recorded; changes tracked.

---

### GOV-06 — Standards compliance should be measurable

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Standards compliance should be measurable; trends should be tracked to improve patterns and reduce governance friction.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `TOGAF9.1-CH48`
- `NIST800-53r5-CA-7`

**Verification / capture**
- Evidence-based: compliance KPIs exist and are reviewed.

---

### GOV-07 — Fast-path eligible work should prefer approved patterns

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Where available, teams should prefer approved patterns/blueprints for common solution types to accelerate delivery and reduce permitting.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **SRC-01** — Prefer simple solutions that reduce cognitive load

**Where derived (references)**
- `TOGAF9.1-CH48`

**Verification / capture**
- Evidence-based: pattern/blueprint is referenced for eligible changes (when applicable).

---

### GOV-08 — Significant decisions should be recorded and discoverable

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Significant architecture decisions should be recorded and discoverable (decision, rationale, trade-offs, and impacted systems).

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **DEA-02** — Ensure data is understandable, discoverable, and traceable

**Where derived (references)**
- `ISO42010-2022`
- `TOGAF9.1-CH23`

**Verification / capture**
- Evidence-based: decision record exists for major changes.

---

### GOV-09 — Standards evaluation should be packaged by change type

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Standards evaluation should be packaged by change type (e.g., “new app”, “new interface”, “data store change”) to reduce friction and improve consistency.

**Derived from principles**
- **SRC-01** — Prefer simple solutions that reduce cognitive load
- **SRO-04** — Prefer automation over manual intervention

**Where derived (references)**
- `INTERNAL-INTAKE-STANDARDS`

**Verification / capture**
- Evidence-based: evaluation templates/packs exist and are used.

---

### GOV-10 — Critical asset records must be reviewed on a defined cadence

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Critical assets must be reviewed on a defined cadence to ensure metadata remains current.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **SRO-03** — Make operability a first-class concern

**Where derived (references)**
- `NIST800-53r5-CA-7`

**Verification / capture**
- Evidence-based: review timestamps and completion metrics exist for critical assets.

---

### GOV-11 — Exceptions must be recorded in a centralized register

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: MEDIUM

**Standard statement(s)**
- Exceptions/waivers must be recorded in a centralized register with expiry and ownership.

**Derived from principles**
- **SRD-03** — Make risk explicit and understandable

**Where derived (references)**
- `INTERNAL-WAIVERS`
- `TOGAF9.1-CH48`

**Verification / capture**
- Presence check: exception register exists and is used.

---

### GOV-12 — Standards ownership and maintenance responsibilities must be explicit

- **Domain**: Governance / Risk
- **TOGAF domain**: Business Architecture
- **Phase**: Phase 2
- **Fast path gate**: No
- **Default severity**: LOW

**Standard statement(s)**
- Standards must have explicit ownership and maintenance responsibilities (who writes, who approves, who reviews).

**Derived from principles**
- **BSA-04** — Align architecture to how the organization operates

**Where derived (references)**
- `TOGAF9.1-CH48`

**Verification / capture**
- Evidence-based: ownership and review cadence exist for the standards catalog.

