# PAT-010 — Secrets & Cryptographic Key Management Pattern (v1)

This is a **reference pattern** for centralized secrets and cryptographic key lifecycle management: secure credential storage, rotation, key generation and distribution, certificate management, and defensible audit trails suitable for demos and production baselines.

---

## Pattern metadata

- **Pattern ID**: `PAT-010`  
- **Name**: Secrets & Cryptographic Key Management Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / InfoSec / Platform  
- **Primary domain**: Security & Risk Architecture  
- **TOGAF domain**: Technology Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**

- Credentials and keys scattered across repos, tickets, spreadsheets, and long-lived virtual machines create rotation blind spots, weak access boundaries, and poor forensic reconstruction. Certificate expiry surprises and ad hoc key distribution multiply outage and breach risk.

**Outcome**

- A single approved control plane for secrets retrieval, dynamic credentials where supported, cryptographic keys with documented lifecycle (generate, store, rotate, revoke), certificates under renewal governance, and tamper-evident audit logs that satisfy security and platform standards for sensitive workloads.

---

## 2) When to use / when not to use

**Use this pattern when**

- Applications, automation, or data services need database passwords, API keys, signing keys, TLS private keys, or workload identity bootstrap secrets.  
- You are demonstrating end-to-end secure delivery: vault paths, KMS-backed encryption, rotation, and audit export to SIEM.

**Do not use this pattern when**

- The material is non-sensitive configuration (use externalized configuration patterns; do not store in a secrets vault without justification).  
- You are defining only network segmentation or pure IAM role design without secret or key material (compose with identity patterns).

**Applicability rules (lightweight)**

- Any system classified as critical or handling sensitive/regulated data must implement this pattern for all machine credentials and production keys.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**

- `SEC-03` — Secrets and credentials must be managed securely  
- `SEC-10` — Secrets must be centrally managed and rotated for critical systems  
- `SEC-12` — Cryptographic key management should include lifecycle controls  
- `PLAT-04` — Sensitive data stores must use encryption at rest  
- `PLAT-10` — Cryptographic key management must be defined for sensitive assets  

**Derived from principles (IDs)**

- `SRD-01` — Address security and risk early  
- `SRD-02` — Design with least privilege and clear access boundaries  
- `SRD-03` — Ensure controls are demonstrable and auditable  

---

## 4) Architecture (high-level design)

**Core components**

- **Secrets vault**: central store with access policies, versioning, and dynamic secrets engines where available.  
- **Applications & automation**: workloads authenticate with workload identity or approved auth method, then read secrets at runtime (never from source).  
- **Key management service (KMS/HSM)**: master keys, envelope encryption, and optional BYOK for regulated data.  
- **Rotation controller**: scheduled or event-driven rotation jobs, dual-credential cutover for databases, and API key rollover playbooks.  
- **Certificate authority pipeline**: issuance, renewal, distribution to ingress/mesh, and expiry monitoring.  
- **Audit & SIEM**: immutable audit stream from vault and KMS with retention aligned to policy.  

**Mermaid (secrets management architecture — vault, applications, KMS, rotation, audit)**

```mermaid
flowchart LR
  subgraph Apps["Applications & batch jobs"]
    A1[Service workloads]
    A2[CI/CD deploy roles<br/>read-only where possible]
  end

  V[(Secrets vault)]
  KMS[(KMS / HSM)]
  ROT[Rotation jobs + policy engine]
  CA[Certificate issuance + renewal monitor]
  AUD[(Audit log store)]
  SIEM[SIEM / analytics]

  A1 -->|authn workload identity| V
  A2 -->|scoped token| V
  V -->|unwrap / DEK| KMS
  ROT --> V
  ROT --> KMS
  CA --> V
  CA --> A1

  V --> AUD
  KMS --> AUD
  ROT --> AUD
  AUD --> SIEM
```

**Mermaid (secret retrieval and rotation — sequence)**

```mermaid
sequenceDiagram
  autonumber
  participant W as Application workload
  participant I as Identity provider
  participant V as Secrets vault
  participant K as KMS / HSM
  participant R as Rotation controller
  participant A as Audit / SIEM

  W->>I: Authenticate (OIDC / mTLS / cloud)
  I-->>W: Short-lived identity token
  W->>V: Request secret (path + policy)
  V->>V: Evaluate policy + audit event
  V->>K: Unwrap data key (if envelope encrypted)
  K-->>V: Ephemeral key material in memory
  V-->>W: Secret payload (time-bounded / dynamic)
  W-->>A: App-level security event<br/>(no secret value)

  Note over R,A: Rotation window
  R->>V: Issue new secret version + dual-write
  R->>W: Signal consumers to pick up vN+1
  W->>V: Read latest allowed version
  V-->>W: New credential
  R->>V: Deprecate vN after grace
  R->>A: Rotation completion + exceptions
```

**Data flows**

- Identity → vault policy evaluation → optional KMS unwrap → short-lived credential to workload; audit events to central store.  
- Rotation → new versions in vault → coordinated consumer refresh → retirement of old versions; KMS key rotation events logged.

**Key decisions**

- **Decision**: Enforce workload identity (or equivalent) for vault access instead of shared static “vault admin” paths embedded in apps.  
  - **Rationale**: Aligns with `SEC-03` / `SRD-02` and reduces lateral movement if a node is compromised.  
  - **Trade-offs**: Requires platform support and onboarding for identity issuance.

- **Decision**: Prefer dynamic database credentials or short-lived tokens over permanent passwords where the platform supports them.  
  - **Rationale**: Satisfies `SEC-10` rotation objectives with less human toil.  
  - **Trade-offs**: Applications must handle credential refresh and connection pooling behavior carefully.

---

## 5) Pattern steps (how to implement)

1. **Classify secrets and keys**  
   - Inventory all machine credentials and key types (symmetric, asymmetric, TLS, signing). Tag by sensitivity and system criticality.

2. **Provision vault and KMS baselines**  
   - Create namespaces/paths per application and environment; separate prod from non-prod.  
   - Configure KMS keys: rotation policy, IAM/K8s access, and BYOK only where mandated (`PLAT-04`, `PLAT-10`).

3. **Define access policies**  
   - Map roles to least-privilege policies (read vs. renew vs. issue).  
   - Deny default; require explicit paths and optional CIDR / identity constraints.

4. **Integrate applications**  
   - Remove secrets from code and build artifacts; load at runtime from vault SDK or sidecar.  
   - Ensure logs never print secret values (`SEC-03`).

5. **Implement rotation**  
   - Choose strategy per secret type: API key rollover, DB dual-user, certificate auto-renewal.  
   - Automate with rotation controller; define grace periods and failure alerts (`SEC-10`, `SEC-12`).

6. **Certificate lifecycle**  
   - Centralize issuance; monitor expiry; integrate with ingress/service mesh renewal.  
   - Store private keys only in vault or platform-managed secret surfaces approved by InfoSec.

7. **Audit and attest**  
   - Stream vault and KMS audit logs to SIEM; retain per policy.  
   - Run periodic access reviews on policies and break-glass accounts (`SRD-03`).

---

## 6) Required configuration / standards-aligned defaults

**Required**

- Approved vault as system of record for machine credentials and private keys.  
- Encryption at rest for secret payloads and backing data stores (`PLAT-04`).  
- Documented key and secret rotation policies for critical systems (`SEC-10`, `PLAT-10`).  
- Audit logging enabled with tamper-evident retention.  
- No secrets in source control (enforced by scanning in CI).

**Recommended**

- Dynamic credentials for databases and cloud APIs where supported.  
- Automated certificate renewal with <30-day expiry alerting.  
- Emergency break-glass procedures with MFA, time limits, and post-incident review.

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**

- Vault namespace/path per application and environment.  
- KMS key identifiers used for envelope encryption or disk encryption linkage.  
- Rotation frequency and last successful rotation timestamp per critical secret.  
- List of identities authorized to read each path (role → policy mapping).  
- SIEM integration status for vault and KMS audit streams.

**Verification rules (suggested)**

- Secret scanning passes on repositories tied to the system.  
- Sample audit query demonstrates read and rotation events for a chosen path.  
- Certificate inventory shows no production cert below renewal threshold without an approved exception.

**Evidence**

- Screenshots or read-only demo of policy and path layout.  
- Link to rotation runbook and last drill record.  
- Export of redacted audit query used in compliance demos.

---

## 8) Operational considerations

- **Availability**: vault outages can block deployments; design HA replicas, caching where safe, and backoff for large fleets.  
- **Blast radius**: shard master keys and application paths so compromise of one path does not unlock all systems.  
- **Performance**: connection storms on rotation; stagger refreshes and pool sizing tests.  
- **Human operations**: document break-glass, on-call rotation for crypto incidents, and vendor support contacts for HSM/KMS.

---

## 9) Security & risk considerations

- **Least privilege**: default-deny policies; periodic review of stale roles and over-scoped CI tokens.  
- **Logging hygiene**: prohibit debug logging of headers or payloads that may contain secrets.  
- **Key custody**: HSM/BYOK decisions documented; export of private keys blocked where policy requires.  
- **Insider risk**: dual control for high-risk operations (policy changes, root tokens, mass rotation).

---

## 10) Compliance notes / exceptions

- Legacy systems that cannot adopt dynamic secrets immediately may use static secrets only with time-bound compensating controls, expedited rotation cadence, and an approved waiver referencing exit criteria.  
- Regulatory contexts may require customer-managed keys and geographic residency for KMS; document mapping to `PLAT-04` / `PLAT-10` evidence packs.  
- When certificate issuance cannot be centralized (e.g., third-party SaaS), record custodian, renewal owner, and monitoring source as part of the compliance narrative.
