# PAT-003 — Secure Batch / File Transfer Integration Pattern (v1)
This pattern is a **reference implementation approach** for integrations that move data via scheduled files (SFTP/MFT/object storage drops) with explicit contracts, ownership, security controls, and operational telemetry.

---

## Pattern metadata

- **Pattern ID**: `PAT-003`  
- **Name**: Secure Batch / File Transfer Integration Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / Platform / InfoSec  
- **Primary domain**: Integration & Interface  
- **TOGAF domain**: Application Architecture  
- **Last reviewed**: 2026-02-04  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Some integrations are inherently file-based (vendor extracts, legacy cores, downstream batch processing). Teams still need a consistent way to implement them without reinventing ownership, contracts, classification, encryption, secrets, retention, failure handling, observability, and dependency documentation.

**Outcome**
- A discoverable, governed file-based interface with:
  - Clear producer/consumer ownership and dependency mapping
  - A versioned file contract (schema + naming + delivery semantics)
  - Documented classification and access controls
  - Encryption in transit and at rest (as required by classification)
  - Safe failure behavior (idempotency, retries, quarantine/DLQ-equivalent)
  - Operational telemetry sufficient for troubleshooting and audit

---

## 2) When to use / when not to use

**Use this pattern when**
- The integration is **scheduled** (hourly/daily/etc.) and file-based.
- The producer cannot (reasonably) support synchronous API or pub/sub streaming.
- The consumer needs controlled reprocessing/backfill by file.

**Do not use this pattern when**
- The integration is request/response and needs immediate outcome (use `PAT-001`).
- The integration is event streaming/pub-sub with near real-time fan-out (use `PAT-002`).

**Applicability rules (lightweight)**
- If `interfaces.protocol` is `SFTP`, `MFT`, `ObjectStorageDrop`, or similar, this pattern is recommended.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- `INT-01` — Interfaces must be inventoried and owned
- `INT-02` — Interfaces must declare protocol, frequency, and direction
- `INT-03` — Sensitive interfaces must declare classification and authentication
- `INT-04` — Interfaces must protect data in transit
- `INT-05` — Interfaces must be designed for safe failure modes
- `INT-06` — Integrations must be observable
- `INT-07` — Interface changes must be versioned and communicated
- `INT-08` — Interfaces must have an explicit contract (schema/format)
- `INT-09` — Interfaces must minimize data exposure
- `INT-11` — Interfaces should support safe retry and idempotency where appropriate
- `INT-12` — Interfaces must be reviewed and retired intentionally
- `APP-06` — Application dependencies must be explicit
- `SEC-01` — Identity and authentication must be defined for access paths
- `SEC-03` — Secrets and credentials must be managed securely
- `PLAT-04` — Sensitive data stores must use encryption at rest
- `PLAT-10` — Cryptographic key management must be defined for sensitive assets
- `OPS-02` — Critical systems must have monitoring, alerting, and log retention
- `DATA-04` — Data movement must be intentional and documented
- `DATA-08` — Data retention and disposal must be managed
- `DATA-10` — Data lineage and traceability must be supported where required

**Derived from principles (IDs)**
- `BSA-03` — Make trade-offs explicit
- `BSA-04` — Align architecture to how the organization operates
- `SRC-03` — Favor consistent approaches across the enterprise
- `SRD-01` — Address security and risk early
- `SRD-02` — Design with least privilege and clear access boundaries
- `SRO-02` — Expect failure and design for recovery
- `SRO-03` — Make operability a first-class concern
- `SRO-04` — Prefer automation over manual intervention

---

## 4) Architecture (high-level design)

**Core components**
- **Producer system**: generates files on a schedule (or by trigger)
- **Transfer mechanism**: SFTP server / managed file transfer (MFT) / object storage landing zone
- **Landing zone**: “drop” area with strict access controls and retention controls
- **Validation/quarantine**: checksum validation, optional malware scanning, quarantine for bad files
- **Consumer system**: pulls files, validates, processes, and archives
- **Key management**: encryption keys (platform-managed where possible)
- **Telemetry**: logs + metrics + alerts for delivery and processing

**Mermaid (context / dependency view)**

```mermaid
flowchart LR
  Producer[Producer System] -->|upload file| Landing[(Landing Zone)]
  Landing -->|pull file| Consumer[Consumer System]

  Landing -->|archive/retention| Archive[(Archive / Retention Store)]
  Landing -->|quarantine| Quarantine[(Quarantine)]

  Producer -->|auth| IAM[(Identity / IAM)]
  Consumer -->|auth| IAM

  Landing -->|keys| KMS[(Key Management)]
  Archive -->|keys| KMS

  Producer -->|logs/metrics| Telemetry[(Telemetry / Observability)]
  Consumer -->|logs/metrics| Telemetry
  Landing -->|access logs| Telemetry
```

**Mermaid (delivery + processing sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant P as Producer System
  participant L as Landing Zone
  participant C as Consumer System
  participant Q as Quarantine
  participant A as Archive / Retention Store
  participant O as Telemetry / Observability

  P->>P: Build file (schema + naming)
  P->>P: Encrypt/sign as required by classification
  P->>L: Upload file + checksum/manifest (TLS)
  L-->>P: Ack (or error)

  C->>L: Poll/list new files
  L-->>C: Provide file metadata
  C->>L: Download file (TLS)
  C->>C: Validate checksum + decrypt + parse schema

  alt Validation success
    C->>C: Process file (idempotent)
    C->>A: Archive file + processing metadata
    C->>L: Mark complete / move to processed
  else Validation failure
    C->>Q: Move file to quarantine + reason
  end

  Note over P,C: Emit delivery and processing telemetry<br/>(interface_id, file_id, correlation_id, outcomes)
  P-->>O: Telemetry
  C-->>O: Telemetry
  L-->>O: Access logs / delivery metrics
```

**Data flows**
- Producer → Landing zone (upload)
- Consumer → Landing zone (download)
- Consumer → Archive (retention + replay support)
- Consumer → Quarantine (bad files + investigation)

**Key decisions**
- **Decision**: Treat files as **contracts** (schema + naming + delivery semantics) and version them intentionally.
  - **Rationale**: Prevents accidental breakage and supports controlled consumer migrations.
  - **Trade-offs**: Requires governance discipline and producer/consumer coordination.

- **Decision**: Make processing **idempotent** (or implement a replay-safe dedupe mechanism).
  - **Rationale**: Batch systems inevitably retry/replay; idempotency avoids duplicate effects.
  - **Trade-offs**: Requires a stable file identifier and dedupe state.

---

## 5) Pattern steps (how to implement)

1. **Define the file contract**
   - Define schema (columns/fields/types), encoding, compression, delimiters (if any).
   - Define naming convention including a stable file identifier (e.g., date + sequence + producer id).
   - Define delivery semantics: full vs delta, watermarking, late-arriving data handling.
   - Define a checksum/manifest mechanism (e.g., sidecar `.sha256` / manifest JSON).

2. **Create / update interface inventory records**
   - Represent the integration in the interface catalog (at minimum one interface record for producer→consumer via transfer mechanism).
   - Populate core fields: `interface_id`, `from_system`, `to_system`, `owner_org_id`, `status`
   - Populate: `protocol`, `frequency`, `direction`
   - Populate: `data_classification` and `auth_method` when applicable
   - Reference the file contract location/version in the interface description (or dedicated contract field if present)

3. **Implement authentication + encryption**
   - Enforce least-privilege access (producer can write only; consumer can read only; restrict by path/prefix/topic equivalent).
   - Ensure encryption in transit (TLS) for upload/download.
   - Ensure encryption at rest for sensitive/regulated data (landing + archive).
   - Manage credentials/keys via approved secret management and platform KMS.

4. **Design safe failure handling**
   - Implement bounded retries for download/processing.
   - Validate checksum/schema before processing.
   - Quarantine invalid files with a clear reason and escalation path.

5. **Implement idempotent processing**
   - Use a stable `file_id` and record processing state (received/validated/processed).
   - Ensure reprocessing does not duplicate side effects (dedupe keys, upserts, immutable append + reconciliation, etc.).

6. **Make the integration observable**
   - Log delivery and processing outcomes with `interface_id`, `file_id`, and correlation identifiers.
   - Create alerts for critical integrations (missing delivery, late delivery, high failure rates, quarantine spikes).
   - Ensure logs are retained per audit/IR expectations for critical assets.

7. **Plan lifecycle + review**
   - Define review cadence for critical batch integrations.
   - Retire unused feeds intentionally; update interface lifecycle status and archive handling.

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Versioned contract reference is discoverable
- TLS for upload/download
- Authentication method declared and implemented
- Encryption at rest for sensitive/regulated data (landing + archive)
- Checksum/manifest validation before processing
- Quarantine mechanism for invalid files
- Idempotent processing or replay-safe dedupe mechanism
- Telemetry exists (logs/metrics; alerts for critical integrations)

**Recommended**
- Producer signing (integrity) for high-risk feeds
- Malware scanning on inbound files where applicable
- Automated schema compatibility checks during producer changes

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**
- `interfaces.interface_id`
- `interfaces.from_system`
- `interfaces.to_system`
- `interfaces.owner_org_id`
- `interfaces.status`
- `interfaces.protocol`
- `interfaces.frequency`
- `interfaces.direction`
- `interfaces.data_classification` (when sensitive)
- `interfaces.auth_method` (when applicable)
- `systems.platform_service_dependencies` (transfer/landing zone dependencies)
- `data_assets.lineage_reference` (for critical datasets/feeds)
- `data_assets.governance_policy_ids` (retention/disposal policy reference for regulated datasets)

**Verification rules (suggested)**
- Presence: required interface fields are populated and ownership is present
- Cross-entity: producer/consumer exist as systems; platform dependency is declared
- Conditional:
  - If classification indicates regulated/sensitive, require encryption-in-transit + encryption-at-rest evidence
  - If feed is critical, require monitoring/alerting and log retention evidence
  - Require an idempotency/dedupe approach when retries/reprocessing are possible

**Evidence**
- Contract link (schema + naming + delivery semantics)
- IAM policy/role reference for producer/consumer access
- KMS/key management reference (where applicable)
- Dashboard/alert policy link(s)
- Runbook link(s) for critical feeds

---

## 8) Operational considerations

- **Monitoring & alerting**: missed/late deliveries, failure rates, quarantine volume, processing latency
- **Logging**: delivery logs + processing logs + access logs for landing zone
- **Runbooks**: replay/backfill process; quarantine triage; consumer recovery steps
- **SLOs** (if applicable): delivery timeliness and processing completion windows
- **DR/backup** (if applicable): landing/archive durability follows platform posture

---

## 9) Security & risk considerations

- **Authentication / authorization**: least privilege; separate producer/consumer identities; rotate credentials
- **Data classification**: minimize payload; avoid regulated fields unless justified; document classification
- **Encryption**: protect in transit; encrypt at rest for sensitive feeds; follow approved crypto/key practices
- **Secrets management**: no credentials in code; use approved secret store; scope secrets to least privilege
- **Threats and mitigations**:
  - Tampered files → checksums/signatures + strict IAM + audit logging
  - Poison files → quarantine + alerts + runbooks
  - Duplicate processing → idempotency/dedupe + replay-safe design

---

## 10) Compliance notes / exceptions

- If a producer/consumer cannot meet encryption/auth requirements due to legacy constraints, a waiver may be required and the work routes to permitting.
- If a consumer cannot implement idempotency for replay/retry scenarios, document the risk and define compensating controls (and seek explicit approval where required).

---

## 11) Reference implementation (optional)

- TBD (add a sample contract + sample landing zone configuration + sample interface record + sample consumer idempotency approach)

