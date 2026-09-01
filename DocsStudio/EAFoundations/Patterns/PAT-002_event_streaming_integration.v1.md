# PAT-002 — Event Streaming Integration Pattern (v1)
This pattern is a **reference implementation approach** for integrating systems using an event bus (pub/sub) with explicit contracts, ownership, security controls, and operational telemetry.

---

## Pattern metadata

- **Pattern ID**: `PAT-002`  
- **Name**: Event Streaming Integration Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / Platform  
- **Primary domain**: Integration & Interface  
- **TOGAF domain**: Application Architecture  
- **Last reviewed**: 2026-02-04  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Teams need to publish and consume domain events without creating fragile point-to-point integrations, while still preserving governance basics: **ownership, contracts, classification, authentication/authorization, failure handling, observability, and change management**.

**Outcome**
- A discoverable, governed event stream with:
  - Explicit owners for producers/consumers and the stream
  - A versioned schema/contract
  - Documented classification and access controls
  - Safe failure behavior (retries, DLQ [Dead-letter Queue] strategy)
  - Measurable operational telemetry (dashboards/alerts/runbooks as applicable)

---

## 2) When to use / when not to use

**Use this pattern when**
- You need one-to-many distribution of business events (multiple consumers).
- You want to decouple producers from consumer release cycles.
- You need replay/backfill capability (or at least controlled reprocessing).

**Do not use this pattern when**
- The interaction is a request/response operation requiring immediate synchronous outcome (use `PAT-001`).
- You are transferring large batch files on a schedule (use a batch/file pattern).

**Applicability rules (lightweight)**
- If an integration is **pub/sub** (Kafka topics, queues, AMQP exchanges, SNS/SQS fanout, etc.), this pattern is recommended.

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
- `INT-10` — Critical interfaces should define throughput and protection expectations
- `INT-11` — Interfaces should support safe retry and idempotency where appropriate
- `INT-12` — Interfaces must be reviewed and retired intentionally
- `APP-06` — Application dependencies must be explicit
- `SEC-01` — Identity and authentication must be defined for access paths

**Derived from principles (IDs)**
- `BSA-03` — Make trade-offs explicit
- `BSA-04` — Align architecture to how the organization operates
- `SRC-03` — Favor consistent approaches across the enterprise
- `SRD-01` — Address security and risk early
- `SRD-02` — Design with least privilege and clear access boundaries
- `SRO-02` — Expect failure and design for recovery
- `SRO-03` — Make operability a first-class concern

---

## 4) Architecture (high-level design)

**Core components**
- **Producer system**: emits domain events (immutable facts) to the bus
- **Event bus / broker**: managed platform service that stores and delivers events
- **Schema registry / contract store**: versioned event schema (or equivalent) for producer/consumer alignment
- **Consumer system(s)**: subscribe and process events
- **Telemetry**: logs/metrics/traces for producer, broker, and consumers
- **Authn/Z**: platform identity/IAM for producer/consumer principals

**Mermaid (context / dependency view)**

```mermaid
flowchart LR
  Producer[Producer System] -->|publish events| Bus[(Event Bus / Broker)]
  Bus -->|deliver events| ConsumerA[Consumer A]
  Bus -->|deliver events| ConsumerB[Consumer B]

  Producer -->|schema publish / reference| Schema[(Schema Registry / Contract Store)]
  ConsumerA -->|schema fetch| Schema
  ConsumerB -->|schema fetch| Schema

  Producer -->|logs/metrics/traces| Telemetry[(Telemetry / Observability)]
  ConsumerA -->|logs/metrics/traces| Telemetry
  ConsumerB -->|logs/metrics/traces| Telemetry
  Bus -->|platform telemetry| Telemetry

  Producer -->|auth/IAM| IAM[(Identity / IAM)]
  ConsumerA -->|auth/IAM| IAM
  ConsumerB -->|auth/IAM| IAM
```

**Mermaid (delivery + failure handling sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant P as Producer System
  participant B as Event Bus / Broker
  participant C as Consumer System
  participant D as Dead-letter Queue (DLQ)
  participant O as Telemetry / Observability

  P->>B: Publish event (TLS) + auth
  B-->>P: Ack (or error)

  B->>C: Deliver event
  alt Consumer success
    C-->>B: Ack/commit offset
  else Consumer failure
    C-->>B: Nack / retry (bounded)
    Note over B,C: Retry policy applies (backoff, max attempts)
    B->>D: After max attempts, send to DLQ
  end

  Note over P,C: Emit logs/metrics/traces<br/>(include interface_id + correlation_id + event_type)
  P-->>O: Telemetry
  C-->>O: Telemetry
  B-->>O: Telemetry
```

**Data flows**
- Producer → Bus (publish)
- Bus → Consumers (delivery)
- Optional: DLQ for poison messages and bounded retries

**Key decisions**
- **Decision**: Treat events as **contracts** (schemas) and version them intentionally.
  - **Rationale**: Consumers can evolve safely; enables backward/forward compatibility practices.
  - **Trade-offs**: Requires schema governance discipline and planned breaking changes.

- **Decision**: Model the event bus as a **platform service dependency** and represent integrations as interface records.
  - **Rationale**: Preserves “from/to system” modeling while capturing pub/sub topology.
  - **Trade-offs**: Requires a consistent convention for topics/streams in interface metadata.

---

## 5) Pattern steps (how to implement)

1. **Define the event stream**
   - Define event names, semantics, and ownership (producer owner + stream owner).
   - Define classification (regulated/sensitive vs not).
   - Define retention and replay expectations (where supported by platform).

2. **Publish a versioned contract**
   - Create/update an event schema (e.g., Avro/JSON schema/Protobuf).
   - Adopt compatibility rules (e.g., backward compatible by default; breaking changes require migration plan + deprecation window).

3. **Create / update interface inventory records**
   - Represent the integration in the interface catalog (at minimum):
     - Producer → Bus (publish interface)
     - Bus → Consumer (consume interface) for each consumer (or one per consumer group, per your modeling convention)
   - Populate core fields: `interface_id`, `from_system`, `to_system`, `owner_org_id`, `status`
   - Populate: `protocol`, `frequency`, `direction`
   - Populate: `data_classification` and `auth_method` when applicable
   - Reference topic/stream name + schema version in the interface description (or dedicated fields if present)

4. **Implement authentication + encryption**
   - Use platform-supported auth (service principals/roles, short-lived tokens, mTLS where supported).
   - Enforce encryption in transit (TLS).
   - Implement least-privilege publish/subscribe permissions.

5. **Design safe failure handling**
   - Use **bounded retries** (attempt caps + exponential backoff).
   - Define poison message handling and DLQ behavior.
   - Ensure consumer processing is **idempotent** where replay/retry is possible.

6. **Make the stream observable**
   - Log/trace event processing with: `interface_id`, `event_type`, `correlation_id`, outcome classification.
   - Implement dashboards/alerts for critical streams (lag, DLQ depth, error rates, throughput).

7. **Plan lifecycle + review**
   - Define review cadence for critical streams.
   - Retire unused topics/consumers intentionally; update interface lifecycle status.

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Authentication method declared and implemented (publish + subscribe)
- TLS (or equivalent) for broker connections
- Versioned schema/contract reference is discoverable
- Bounded retries and a defined poison-message strategy for critical streams
- Telemetry exists (logs/metrics; alerts for critical streams)

**Recommended**
- Schema registry with compatibility enforcement
- DLQ for poison messages on critical streams
- Consumer lag SLOs for critical streams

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
- `systems.platform_service_dependencies` (event bus dependency for producer/consumers)

**Verification rules (suggested)**
- Presence: required interface fields are populated for producer→bus and bus→consumer relationships per modeling convention
- Cross-entity: referenced systems exist; event bus exists as a platform service/system record
- Conditional:
  - If classification indicates regulated/sensitive, require `auth_method` + encryption-in-transit evidence
  - If stream is critical, require observability evidence (dashboards/alerts) and a failure handling strategy (retry/DLQ)
  - If retries/replay are enabled, require idempotency evidence for consumer processing

**Evidence**
- Schema/contract link (registry entry or repo artifact)
- IAM policy/role reference for publish/subscribe
- Dashboard/alert policy link(s)
- Runbook link(s) for critical streams

---

## 8) Operational considerations

- **Monitoring & alerting**: consumer lag, DLQ depth, error rate, publish failures, throughput
- **Logging**: structured event processing logs; avoid sensitive payload logging
- **Runbooks**: replay/backfill procedures; DLQ triage; consumer recovery steps
- **SLOs** (if applicable): lag/latency expectations for critical consumers
- **DR/backup** (if applicable): follow platform posture for broker durability

---

## 9) Security & risk considerations

- **Authentication / authorization**: least privilege publish/subscribe rights; prefer short-lived credentials
- **Data classification**: minimize payload to required fields; avoid sensitive data unless justified; document classification
- **Encryption**: in transit; follow platform key management guidance if applicable
- **Secrets management**: no secrets in code; use approved secret store
- **Threats and mitigations**:
  - Poison messages → bounded retries + DLQ (Dead-letter Queue) + runbooks
  - Unauthorized subscriptions → IAM policy controls + audit logging
  - Schema drift → schema registry + compatibility rules + change communication

---

## 10) Compliance notes / exceptions

- If a producer/consumer cannot meet encryption/auth requirements due to legacy constraints, a waiver may be required and the work routes to permitting.
- If a consumer cannot be made idempotent for replay/retry scenarios, document the risk and define compensating controls (and seek explicit approval where required).

---

## 11) Reference implementation (optional)

- TBD (add a sample producer/consumer pair + sample interface records + schema evolution example)

