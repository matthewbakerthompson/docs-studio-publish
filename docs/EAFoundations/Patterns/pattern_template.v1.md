# Architecture Pattern Template (v1)

Use this template to propose or publish a **repeatable implementation pattern** that helps teams comply with enterprise standards while accelerating delivery.

Patterns are **implementation solutions**, not requirements. A pattern should:
- Be **copyable** (teams can implement it with minimal translation)
- Make **trade-offs explicit**
- Include **verification / capture hooks** (so standards-as-code can validate usage)
- Declare **which standards it satisfies** (traceability)

---

## Pattern metadata

- **Pattern ID**: `PAT-XXX`  
- **Name**:  
- **Status**: Draft | Approved | Deprecated  
- **Version**: `v1.0`  
- **Owner group**: EA | DG | InfoSec | Platform | Other  
- **Primary domain**: Application Architecture | Data Architecture & Information | Integration & Interface | Operability, Reliability & Lifecycle | Platform, Infrastructure & Hosting | Security & Risk Architecture | Vendor & External Dependency  
- **TOGAF domain**: Business Architecture | Application Architecture | Data Architecture | Technology Architecture  
- **Last reviewed**: YYYY-MM-DD  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- What recurring problem does this solve?

**Outcome**
- What does “good” look like if implemented correctly?

---

## 2) When to use / when not to use

**Use this pattern when**
- 

**Do not use this pattern when**
- 

**Applicability rules (lightweight)**
- If … then pattern applies / recommended

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- (e.g., `INT-01`, `INT-03`, `APP-06`, `SEC-01`)

**Derived from principles (IDs)**
- (e.g., `SRO-03`, `SRD-01`, `SRC-03`)

**Where derived (references)**
- (Optional) Reference IDs from `docs/standards/governance_references.v1.csv`

**Compliance mapping (required for each listed standard)**
- `applicability_rules`: when the standard applies in this pattern context
- `required_fields`: metadata fields teams must capture
- `verification_rules`: machine-verifiable checks
- `evidence_requirements`: proof links/IDs required for auditability
- `waiver_policy` trigger: when permitting is required

---

## 4) Architecture (high-level design)

**Core components**
- Component A — purpose
- Component B — purpose

**Data flows**
- Describe producer/consumer flows and trust boundaries.

**Key decisions**
- Decision: …
  - Rationale: …
  - Trade-offs: …

---

## 5) Pattern steps (how to implement)

1. Step …
2. Step …
3. Step …

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Setting / control …

**Recommended**
- Setting / control …

---

## 7) Verification / capture (how we prove pattern adoption)

This section is critical: it enables automated standards evaluation (e.g., via intake metadata validation and evidence checks).

**Required capture fields (minimum)**
- `systems.system_id` …
- `interfaces.interface_id` …
- Any pattern-specific metadata fields (if you propose new ones)

**Verification rules (suggested)**
- Presence checks
- Cross-entity checks
- Evidence requirements (links/IDs)

**Evidence**
- Link(s) to repo, deployment config, dashboards, etc.

---

## 8) Pattern implementation template (copy/paste for delivery teams)

Use this block to connect pattern intent to concrete implementation metadata and evidence.

```yaml
pattern_application:
  pattern_id: PAT-XXX
  implementation_name: "<team specific implementation name>"
  change_reference: "<change ticket / epic / request id>"
  owner_org_id: "<ORG-ID>"
  owner_contact: "<name or team alias>"

  scope:
    in_scope_systems:
      - system_id: "<SYS-ID>"
        role: "consumer|producer|both"
    out_of_scope_notes: "<optional>"

  metadata_capture:
    systems:
      - system_id: "<required>"
        owner_org_id: "<required>"
        criticality: "<required>"
    interfaces:
      - interface_id: "<required>"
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
        versioning_strategy: "<required>"

  standards_assertions:
    - standard_id: "<STD-ID>"
      applies: true
      applicability_reason: "<why it applies>"
      required_fields_satisfied: true
      verification_rule_refs:
        - "<rule id or expression>"
      evidence_links:
        - "<dashboard/repo/doc link>"
      status: "PASS|WARN|FAIL|WAIVED"
      notes: "<optional>"

  operational_readiness:
    monitoring_dashboard: "<required for critical integrations>"
    alert_policy: "<required for critical integrations>"
    runbook_link: "<required for critical integrations>"
    retry_strategy: "<none|bounded_retry>"
    idempotency_strategy: "<key/header/hash/na>"

  security_readiness:
    encryption_in_transit: true
    authn_authz_model: "<oauth2|mTLS|other>"
    secrets_storage: "<approved store>"
    threat_notes: "<key risks and mitigations>"

  approval_and_exceptions:
    is_key_control_eligible: true
    waiver_required: false
    waiver_reference: "<required when waiver_required=true>"
```

**Minimum completion criteria**
- Every `required_fields` item for applicable standards is populated.
- At least one verification rule and one evidence artifact per applicable blocking standard.
- Any unmet blocking standard includes waiver metadata and approver reference.

---

## 9) Operational considerations

- **Monitoring & alerting**:
- **Logging**:
- **Runbooks**:
- **SLOs** (if applicable):
- **DR/backup** (if applicable):

---

## 10) Security & risk considerations

- **Authentication / authorization**:
- **Data classification**:
- **Encryption**:
- **Secrets management**:
- **Threats and mitigations**:

---

## 11) Compliance notes / exceptions

- Known acceptable deviations (if any)
- Waiver triggers (what would require permitting / waiver)

---

## 12) Reference implementation (optional but preferred)

- Repo link:
- Example config snippets:
- Example deployment manifests:

---

## 13) FAQ (optional)

- Q:
  - A:

