> **Inherited and superseded.** This document describes the operating model
> of the organization CardWorks inherited its starter architecture corpus
> from. It is not CardWorks guidance and nothing in it is in force. It is
> retained unedited for provenance. The "Fast path" terminology it uses is
> retired at CardWorks; see [the folder note](README.md), and
> `docs/EAFoundations/Standards/` for what CardWorks actually requires.

# Standards Planning (Architecture Method)

---

## 1) Standards hierarchy (layered by granularity)

We model standards content in four layers:

1. **Principles**  
   Broad themes that explain *why* (e.g., "Security & Risk by Design", "API-First", "Data Quality at Source").

2. **Standards**  
   Concrete, testable requirements (e.g., "All APIs must publish a versioned contract").

3. **Patterns**  
   Repeatable implementation solutions (e.g., "Standard API gateway pattern", "Event-driven integration pattern").

4. **Guidance**  
   Best-practice advice that is useful but not a strict standard.

Each **Standard** MUST:
- include a **clear statement**
- list **Derived from principles** (traceability)
- define **Verification / Capture** (how we validate compliance)

Principles are defined in `docs/standards/standards_principles.md`.

---

## 2) Standards domains (primary taxonomy)

Standards are organized into operational domains that match how teams think and work:

- **Application Architecture**  
- **Data Architecture & Information**  
- **Integration & Interface**  
- **Operability, Reliability & Lifecycle**  
- **Platform, Infrastructure & Hosting**  
- **Security & Risk Architecture**  
- **Vendor & External Dependency**  

Each standard also carries a **TOGAF domain tag** for alignment and reporting.

**Domain to TOGAF mapping (guideline)**

| Standards domain | TOGAF domain tag |
| --- | --- |
| Application Architecture | Application Architecture |
| Data Architecture & Information | Data Architecture |
| Integration & Interface | Application Architecture |
| Operability, Reliability & Lifecycle | Technology Architecture |
| Platform, Infrastructure & Hosting | Technology Architecture |
| Security & Risk Architecture | Business Architecture or Technology Architecture |
| Vendor & External Dependency | Business Architecture |

---

## 3) When standards apply

Standards apply to **all relevant work**, not just "architecture" projects. Use this rule of thumb:

Standards apply when work:
- introduces or changes **capabilities, applications, or data assets**
- impacts **security, compliance, or availability**
- creates **enterprise-wide** implications

Architecture Review helps determine *which* standards apply in context.

---

## 4) Conditional governance model (alignment with standards_planning2)

We operate **one intake with two paths**, driven by standards and metadata:

- **Path A — Governed Permitting**  
  Permit to Build → Permit to Prod → Permit to Operate (ARB involved)

- **Path B — Standards-Assured Fast Path**  
  No permits, no ARB. Teams self-attest and the system verifies adherence.

**Path decision inputs** (rule-driven, not subjective):
- Change type (new vs change)
- Risk / impact
- Data sensitivity
- Use of approved patterns
- Completeness of mandatory metadata
- Executable standards results (**PASS / FAIL / WARN / WAIVE**)

---

## 5) Standards assurance engine (executable standards)

The standards library is not just text — it must be executable. Each standard record needs:

- **Applicability rules** (when it applies)
- **Mandatory vs optional metadata**
- **Blocking vs non-blocking**
- **Waiver policy**
- **Evidence requirements**
- **Result model** (per request, per standard)
- **Approved pattern registry** (used to qualify for fast path)

This engine powers the fast path and reduces ARB load over time.

---

## 6) Standards hub page (design intent)

The hub should:
- keep standards **digestible** (top-level domains + list of standards)
- link to **subpages** for each domain
- maintain **traceability** to principles and verification mechanisms

Recommendation: **Markdown pages in repo** (source of truth) with optional publishing to SharePoint/Confluence.

---

## 7) Example standard (format)

**INT-06 — Integrations Must Be Observable**

**Standard statement(s)**  
- Integrations must provide sufficient logging and monitoring to detect failures and support troubleshooting.  
- For high-impact integrations, alerting must be in place to notify appropriate support teams.

**Derived from principles**  
- Scalability, Resilience & Operability  
- Security & Risk by Design

**Verification / Capture**  
- **Capture field**: `interfaces.observability_level` (Enum: None, Basic, Full)  
- **Verification rule**: if `criticality=High`, then `observability_level=Full`  
- **Evidence**: monitoring tool ID or alert policy reference

---

## 8) Capture mechanisms (standards verification)

We must **collect evidence** that standards are followed, not just document them.

### Example: "All apps must have an App ID"

- **Standard**: All applications must have a valid App ID.  
- **Capture**: `systems.system_id` is required; `systems.owner_org_id` must be populated.  
- **Verification**:  
  - On API submit, reject if `system_id` is missing.  
  - Nightly rule: flag any system with missing App ID or owner.

### Example: "All APIs must publish a versioned contract"

- **Capture**: `interfaces.data_contract` must be populated; add `interfaces.contract_version`.  
- **Verification**: On publish, block any interface with missing contract metadata.

### Example: "All sensitive data must have classification"

- **Capture**: `data_assets.classification` and `pii_flag`.  
- **Verification**: If `pii_flag=Yes`, classification cannot be `Public`.

---

## 9) Next steps to operationalize

1. **Define Principles list** (authoritative list in repo).  
2. **Define Standards list** by domain (start with Application Architecture).  
3. For each standard:
   - **Derived from** principle(s)
   - **Capture fields**
   - **Verification rule**
4. Add **policy checks** (API validation + nightly audits).

The v1 definitive set lives in:
- `docs/standards/standards_catalog.v1.md`
- `docs/standards/standards_catalog.v1.csv`

The full enterprise set lives in:
- `docs/standards/standards_catalog.enterprise.v1.md`
- `docs/standards/standards_catalog.enterprise.v1.csv`

Note: `standards_catalog.enterprise.v1` is intended as a **reasonable baseline** (thorough + semi-lightweight), not an exhaustive mapping of every external framework control.

---

## 10) Open questions

- Which system will host the standards hub (Markdown vs SharePoint vs Confluence)?
- Who owns each domain’s standards (EA vs DG vs InfoSec)?
- What compliance reporting cadence is required (weekly/monthly)?