# PAT-001 — Standard API Integration Pattern (v1)
This is a **reference pattern** teams can copy to implement a well-governed, observable integration between two internal systems using a versioned API contract.

---

## Pattern metadata

- **Pattern ID**: `PAT-001`  
- **Name**: Standard API Integration Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / Platform  
- **Primary domain**: Integration & Interface  
- **TOGAF domain**: Application Architecture  
- **Last reviewed**: 2026-02-04  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Teams need a consistent way to integrate systems without reinventing how we do ownership, contracts, auth, classification, observability, and dependency documentation.

**Outcome**
- A discoverable interface record, with clear owners, defined protocol/frequency/direction, explicit contract reference, classification/auth, and operational telemetry sufficient for troubleshooting.

---

## 2) When to use / when not to use

**Use this pattern when**
- You are creating or changing a system-to-system integration.
- You can represent the integration as an API-style interface with a clear consumer and producer.

**Do not use this pattern when**
- The integration is batch file transfer with offline scheduling (use a batch/file pattern instead).
- The integration is event streaming/pub-sub (use an event streaming pattern instead).

**Applicability rules (lightweight)**
- If a change introduces `interfaces.*` records, this pattern is recommended.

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
- `INT-11` — Interfaces should support safe retry and idempotency where appropriate
- `APP-06` — Application dependencies must be explicit
- `SEC-01` — Identity and authentication must be defined for access paths

**Derived from principles (IDs)**
- `BSA-03` — Make trade-offs explicit
- `BSA-04` — Align architecture to how the organization operates
- `SRC-03` — Favor consistent approaches across the enterprise
- `SRD-01` — Address security and risk early
- `SRO-03` — Make operability a first-class concern

---

## 4) Architecture (high-level design)

**Core components**
- **Producer system**: serves the API (or publishes the endpoint)
- **Consumer system**: calls the API
- **Authn/Z**: enterprise identity provider + token validation (method depends on platform)
- **Telemetry**: logs + metrics + alerting for the integration

**Mermaid (context / dependency view)**

```mermaid
flowchart LR
  Consumer[Consumer System] -->|API call| Producer[Producer System]

  Consumer -->|logs/metrics/traces| Telemetry[(Telemetry / Observability)]
  Producer -->|logs/metrics/traces| Telemetry

  Consumer -->|token request| IdP[(Enterprise IdP)]
  IdP -->|token| Consumer
  Consumer -->|token| Producer
```

**Mermaid (request sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant C as Consumer System
  participant I as Enterprise IdP
  participant P as Producer System
  participant O as Telemetry / Observability

  C->>I: Request token (per approved auth method)
  I-->>C: Token
  C->>P: Call API (TLS) + token
  P-->>C: Response (success/fail)

  Note over C,P: Emit integration logs/metrics/traces<br/>(include interface_id + correlation_id)
  C-->>O: Send telemetry
  P-->>O: Send telemetry
```

**Data flows**
- Consumer → Producer (request)
- Producer → Consumer (response)
- Both systems emit logs/metrics to enterprise telemetry stack

**Key decisions**
- **Decision**: Use a versioned contract (OpenAPI, JSON schema, etc.) stored in a repo and referenced from the interface record.
  - **Rationale**: Enables change safety and downstream impact analysis.
  - **Trade-offs**: Requires discipline for versioning/deprecation and keeping docs current.

---

## 5) Pattern steps (how to implement)

1. **Create / update `interfaces.csv` record**
   - Set `interface_id`, `from_system`, `to_system`, `owner_org_id`, `status`
   - Populate `protocol`, `frequency`, `direction`
   - Populate `data_classification` and `auth_method` where applicable
   - Add contract reference in the interface description (or a dedicated contract field if present)

2. **Implement authentication and encryption-in-transit**
   - Ensure auth method is implemented as described in `interfaces.auth_method`
   - Ensure TLS (or equivalent) for the chosen protocol

3. **Design safe failure behavior**
   - Define timeouts, bounded retries, and error handling behavior for expected failure modes
   - Where retries are possible, define an idempotency strategy (e.g., idempotency keys for POST-like operations)

4. **Make the integration observable**
   - Ensure logs include: interface identifier, correlation id, failure reason class
   - Create dashboards/alerts for critical integrations

5. **Version changes**
   - If the contract change is breaking: publish a migration plan + deprecation window

---

## 6) Required configuration / standards-aligned defaults

**Required**
- TLS enabled for the interface (as applicable)
- Authentication method declared and implemented
- Logging/monitoring artifacts exist for critical tiers

**Recommended**
- Idempotency/retry strategy for requests where repetition is possible
- Consumer timeouts and bounded retries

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
- `systems.platform_service_dependencies` (when integration introduces platform dependencies)

**Verification rules (suggested)**
- Presence: required interface fields are populated
- Cross-entity: `from_system` and `to_system` exist in `systems.csv`
- Conditional:
  - If `data_classification` indicates regulated/sensitive, require `auth_method` + encryption-in-transit evidence
  - If retries are used, require idempotency strategy evidence (header/key approach or equivalent)
  - If integration is critical, require observability evidence links

**Evidence**
- Contract link (OpenAPI/schema)
- Dashboard / alert policy link(s)
- Runbook link (for critical integrations)

---

## 8) Team implementation template (copy/paste)

Use this template to capture implementation-specific metadata and connect each applicable standard to proof.

```yaml
pattern_application:
  pattern_id: PAT-001
  implementation_name: "<integration name>"
  change_reference: "<ticket/epic/cr-id>"
  implementation_owner_org_id: "<ORG-ID>"
  implementation_owner_contact: "<team alias>"

  systems:
    consumer_system_id: "<maps to interfaces.from_system>"
    producer_system_id: "<maps to interfaces.to_system>"
    platform_service_dependencies:
      - "<optional maps to systems.platform_service_dependencies>"

  interface_record:
    interface_id: "<required>"
    from_system: "<required>"
    to_system: "<required>"
    owner_org_id: "<required>"
    status: "<required>"
    protocol: "<required>"
    frequency: "<required>"
    direction: "<required>"
    data_classification: "<required when sensitive>"
    auth_method: "<required when applicable>"
    contract_reference: "<required>"
    contract_version: "<required>"

  reliability_controls:
    timeout_policy: "<required>"
    retry_policy: "<none|bounded>"
    idempotency_strategy: "<required when retry_policy != none>"
    failure_modes_documented: true

  observability:
    logs_include_interface_id: true
    logs_include_correlation_id: true
    dashboard_link: "<required for critical integrations>"
    alert_policy_link: "<required for critical integrations>"
    runbook_link: "<required for critical integrations>"

  security:
    encryption_in_transit: true
    authn_authz_model: "<oauth2|mTLS|other approved method>"
    secrets_management_approach: "<approved secret store>"

  standards_assertions:
    - standard_id: "INT-01"
      applies: true
      required_fields_satisfied: true
      verification_rule_refs:
        - "Presence: interfaces.interface_id, interfaces.owner_org_id"
      evidence_links:
        - "<interface catalog link>"
      status: "PASS|WARN|FAIL|WAIVED"
    - standard_id: "INT-03"
      applies: "<true when sensitive>"
      required_fields_satisfied: "<true|false>"
      verification_rule_refs:
        - "Conditional: sensitive classification -> auth_method present"
      evidence_links:
        - "<security control evidence link>"
      status: "PASS|WARN|FAIL|WAIVED"

  approval_and_exceptions:
    is_key_control_eligible: true
    waiver_required: false
    waiver_reference: "<required if waiver_required=true>"
```

**Standards completion checklist**
- `INT-01`: inventory + ownership captured in `interfaces.interface_id` and `interfaces.owner_org_id`.
- `INT-02`: protocol/frequency/direction populated.
- `INT-03` and `SEC-01`: classification/auth fields populated where applicable.
- `INT-04`: encryption-in-transit declared with evidence.
- `INT-05` and `INT-11`: failure handling, timeout/retry, and idempotency strategy documented.
- `INT-06`: observability evidence linked.
- `INT-07` and `INT-08`: contract reference + versioning and change communication captured.
- `APP-06`: platform dependency impacts captured in `systems.platform_service_dependencies` if introduced.

---

## 9) Operational considerations

- **Monitoring & alerting**: dashboards for latency/error rate; alerts for sustained failures
- **Logging**: structured logs with correlation id; no sensitive payload logging
- **Runbooks**: escalation path + common failure modes

---

## 10) Security & risk considerations

- **Authentication / authorization**: least privilege for integration principals; rotate credentials
- **Data classification**: ensure only required fields are exchanged; classify payloads
- **Encryption**: protect in transit; follow platform guidance for crypto
- **Secrets management**: no secrets in code; use approved secret store

---

## 11) Compliance notes / exceptions

- If a producer cannot meet encryption/auth requirements due to legacy constraints, a waiver may be required and the work routes to permitting.

---

## 12) Reference implementation (optional)

- TBD (add a sample repo/service skeleton + sample `interfaces.csv` record)

