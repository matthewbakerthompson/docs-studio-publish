# PAT-006 — Vendor Onboarding & Risk Assessment Pattern (v1)

This is a **reference pattern** for onboarding a new external vendor or third-party service with consistent risk assessment, contractual requirements, and ongoing governance expectations.

---

## Pattern metadata

- **Pattern ID**: `PAT-006`  
- **Name**: Vendor Onboarding & Risk Assessment Pattern  
- **Status**: Approved  
- **Version**: `v1.0`  
- **Owner group**: EA / InfoSec / Procurement  
- **Primary domain**: Vendor & External Dependency  
- **TOGAF domain**: Business Architecture  
- **Last reviewed**: 2026-02-11  

---

## 1) Intent (what this pattern is for)

**Problem statement**
- Teams adopt external vendors, SaaS platforms, and third-party services without a consistent process for evaluating risk, establishing contractual security requirements, defining exit plans, or establishing ongoing monitoring. This creates shadow vendor relationships, unmanaged supply chain risk, and difficulty responding to vendor incidents or regulatory inquiries.

**Outcome**
- A governed vendor relationship with documented ownership, risk tiering, contractual security requirements, exit/portability plan, and ongoing monitoring expectations proportional to criticality.

---

## 2) When to use / when not to use

**Use this pattern when**
- You are onboarding a new external vendor, SaaS platform, or managed service.
- You are materially expanding the scope of an existing vendor relationship (new data types, new criticality tier).
- You are performing a periodic review of a critical vendor.

**Do not use this pattern when**
- The dependency is on an internal shared service (use PAT-004 for system registration).
- The vendor provides only commodity infrastructure already approved at the platform level (e.g., a pre-approved cloud region).

**Applicability rules (lightweight)**
- If a change introduces a new external `provider` in `systems.*` or a new vendor data processing relationship, this pattern is recommended.

---

## 3) Standards & principles traceability (why this exists)

**Satisfies standards (IDs)**
- `VEND-01` — External services must be identified and owned
- `VEND-02` — Supplier agreements must include security requirements
- `VEND-03` — Supplier services must be monitored and change-managed
- `VEND-04` — ICT supply chain risk should be managed for critical vendors
- `VEND-05` — Exit plans must exist for critical external dependencies
- `VEND-07` — Supplier relationships should be inventoried and risk-tiered
- `VEND-08` — Supplier service levels and support expectations should be defined for critical dependencies
- `VEND-09` — Vendor data return and deletion expectations must be defined for regulated data
- `VEND-10` — Vendor continuity expectations should exist for critical services
- `VEND-11` — Subprocessors and downstream dependencies should be disclosed for critical vendors
- `VEND-12` — Vendor change notification expectations should exist for critical dependencies
- `SEC-05` — Threat modeling or risk assessment must be performed for high-impact changes

**Derived from principles (IDs)**
- `BSA-01` — Architecture decisions should support business outcomes
- `BSA-03` — Make trade-offs explicit
- `SRC-03` — Favor consistent approaches across the enterprise
- `SRD-01` — Address security and risk early
- `SRD-03` — Make risk explicit and understandable
- `SRO-02` — Expect failure and design for recovery

---

## 4) Architecture (high-level design)

**Core components**
- **Vendor / External Service**: the third-party dependency being onboarded
- **Vendor Register**: enterprise inventory of vendor relationships with risk tiering
- **Risk Assessment**: structured evaluation of security, operational, and business risk
- **Contractual Framework**: security addendum, SLA, data processing terms
- **Ongoing Monitoring**: periodic review cadence and incident response expectations

**Mermaid (onboarding flow)**

```mermaid
flowchart TD
  Team[Requesting Team] -->|1. Identify need| Assessment[Risk Assessment]
  Assessment -->|2. Risk tier assigned| Register[(Vendor Register)]
  Register -->|3. Contractual review| Legal[Legal / Procurement]
  Legal -->|Security addendum| Register
  Legal -->|SLA / support terms| Register
  Team -->|4. Data handling terms| DPA[Data Processing Agreement]
  DPA --> Register
  Team -->|5. Exit plan| Exit[Exit / Portability Plan]
  Exit --> Register
  Register -->|6. Monitoring cadence set| Monitoring[Ongoing Monitoring]
```

**Mermaid (risk tiering decision)**

```mermaid
flowchart TD
  Start[New Vendor] --> Q1{Processes regulated data?}
  Q1 -->|Yes| Critical[Critical Tier — Full assessment]
  Q1 -->|No| Q2{Business-critical dependency?}
  Q2 -->|Yes| Critical
  Q2 -->|No| Q3{Handles internal data?}
  Q3 -->|Yes| Standard[Standard Tier — Standard assessment]
  Q3 -->|No| Low[Low Tier — Lightweight assessment]
  Critical --> Full[Full: security assessment + contractual + exit plan + quarterly review]
  Standard --> Moderate[Standard: security questionnaire + contractual + annual review]
  Low --> Light[Low: registration + basic terms + biennial review]
```

**Key decisions**
- **Decision**: Risk-tier the vendor relationship before determining the depth of assessment.
  - **Rationale**: Not every vendor needs a full security assessment. Proportionality reduces friction while ensuring critical dependencies get appropriate scrutiny.
  - **Trade-offs**: Requires consistent criteria for risk tiering; teams may dispute tier assignments.

---

## 5) Pattern steps (how to implement)

1. **Identify and register the vendor**
   - Record in the vendor register: vendor name, service description, requesting team, owner
   - Set initial risk tier based on data sensitivity and business criticality

2. **Conduct risk assessment**
   - For Critical: full security assessment, threat model review, supply chain evaluation
   - For Standard: security questionnaire, review of certifications/SOC reports
   - For Low: lightweight registration and basic contractual terms

3. **Establish contractual requirements**
   - Security addendum covering: encryption, access controls, incident notification, audit rights
   - SLA/support terms for critical dependencies
   - Data processing agreement if vendor handles regulated/personal data

4. **Define data handling expectations**
   - Where vendor stores/processes regulated data: define return and deletion expectations
   - Document subprocessors if applicable
   - Ensure DLP/egress controls are addressed

5. **Create exit / portability plan**
   - For critical dependencies: document how to extract data, migrate to alternative, and wind down
   - Include timeline expectations and contractual provisions for offboarding

6. **Establish ongoing monitoring**
   - Set review cadence proportional to risk tier
   - Define change notification expectations for critical vendors
   - Define incident response / escalation path for vendor-related issues

---

## 6) Required configuration / standards-aligned defaults

**Required**
- Vendor record with ownership, risk tier, and service description
- Risk assessment completed proportional to tier
- Contractual security terms for Standard and Critical tiers
- Data return/deletion terms where regulated data is processed

**Recommended**
- Exit/portability plan for critical dependencies
- Subprocessor disclosure for critical vendors
- BCP/DR posture understanding for critical vendors
- Vendor change notification channel established

---

## 7) Verification / capture (how we prove pattern adoption)

**Required capture fields (minimum)**
- Vendor name and identifier
- Service description
- Owning team / relationship owner
- Risk tier (Critical / Standard / Low)
- Data types processed (and classification)
- Contractual reference (security addendum, DPA)
- Review cadence

**Verification rules (suggested)**
- Presence: vendor record populated with ownership and tier
- If Critical tier: require full risk assessment, SLA, exit plan, quarterly review cadence
- If vendor processes regulated data: require DPA and data return/deletion terms
- Review dates must be current (not stale beyond cadence)

**Evidence**
- Vendor register record
- Risk assessment report (or questionnaire results)
- Contractual references (security addendum, SLA, DPA)
- Exit plan document (for critical vendors)
- Most recent review record

---

## 8) Operational considerations

- **Vendor incidents**: establish a vendor incident response playbook for critical dependencies
- **Review cadence**: Critical quarterly, Standard annually, Low biennially
- **Concentration risk**: monitor for over-reliance on a single vendor across multiple critical services
- **Change management**: material vendor changes (pricing, ownership, subprocessor) should trigger re-assessment

---

## 9) Security & risk considerations

- **Supply chain risk**: for critical vendors, understand subprocessor chain and geographic data processing locations
- **Access controls**: vendor access to enterprise systems/data must follow least privilege
- **Incident notification**: contractual SLA for vendor to notify of security incidents (typically 24-72 hours)
- **Audit rights**: retain contractual right to audit or request evidence for critical vendors

---

## 10) Compliance notes / exceptions

- Vendors already under contract at the time this pattern is adopted should be assessed retrospectively, prioritizing Critical tier relationships.
- Emergency/temporary vendor engagements may defer full assessment but must be flagged and time-boxed for retrospective completion.

---

## 11) Assessment template — Vendor risk evaluation checklist

```
VENDOR RISK ASSESSMENT CHECKLIST
=================================

Vendor Name:       ____________________
Service:           ____________________
Requesting Team:   ____________________
Risk Tier:         [ ] Critical  [ ] Standard  [ ] Low
Date:              ____________________

DATA & CLASSIFICATION
[ ] What data types does the vendor access/process/store?
[ ] Classification: Public / Internal / Confidential / Restricted
[ ] Does the vendor process PII? (If yes, DPA required)
[ ] Are subprocessors involved? (List if known)

SECURITY POSTURE
[ ] Does the vendor hold relevant certifications? (SOC 2, ISO 27001, etc.)
[ ] How is data encrypted? (In transit / at rest)
[ ] How is access controlled? (SSO, MFA, role-based)
[ ] What is the incident notification SLA?
[ ] Has a penetration test been performed in the last 12 months?

OPERATIONAL RESILIENCE
[ ] What are the vendor's uptime/SLA commitments?
[ ] Does the vendor have a documented BCP/DR program?
[ ] What is the escalation path for service issues?

CONTRACTUAL
[ ] Security addendum in place?
[ ] Data processing agreement in place? (if regulated data)
[ ] Data return/deletion terms defined?
[ ] Exit/portability provisions defined? (for critical)
[ ] Change notification obligations defined?

REVIEW CADENCE
[ ] Next review date: ____________________
[ ] Review owner: ____________________
```
