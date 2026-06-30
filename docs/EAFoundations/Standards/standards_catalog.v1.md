# Standards Catalog (v1)

This catalog is the **definitive v1** set of enterprise architecture standards that we will socialize and operationalize first. We’re intentionally starting with two domains:

- **Data Architecture & Information**
- **Application Architecture**

Each standard is written to be:
- **Understandable** (clear statements)
- **Traceable** (mapped to specific principles, not just the principle domain)
- **Enforceable** (required metadata + verification + evidence)

Definitions:
- **Phase 1** standards are the initial baseline for the **standards‑assured fast path**.
- **Fast path gate** means this is a **non‑negotiable** fast path check. If the standard applies and the result is **FAIL**, the change cannot proceed via fast path; it must route to the **permitting path** (or obtain an explicit waiver).

Principles and principle IDs are defined in `docs/standards/standards_principles.md`.

---

## Summary (v1 starter set)

| ID | Title | Domain | TOGAF | Phase | Fast path gate |
| --- | --- | --- | --- | --- | --- |
| DATA-01 | Data ownership and stewardship must be defined | Data Architecture & Information | Data | Phase 1 | Yes |
| DATA-02 | Data must be classified and handled appropriately | Data Architecture & Information | Data | Phase 1 | Yes |
| DATA-03 | Authoritative sources of data must be identified | Data Architecture & Information | Data | Phase 1 | No |
| DATA-04 | Data movement must be intentional and documented | Data Architecture & Information | Data | Phase 1 | No |
| DATA-05 | Data duplication must be minimized and understood | Data Architecture & Information | Data | Phase 1 | No |
| DATA-06 | Data structures and definitions must be understandable | Data Architecture & Information | Data | Phase 1 | No |
| DATA-07 | Data access must be controlled and appropriate | Data Architecture & Information | Data | Phase 1 | Yes |
| DATA-08 | Data retention and disposal must be managed | Data Architecture & Information | Data | Phase 1 | Yes |
| DATA-09 | Analytical and operational data uses must be delineated | Data Architecture & Information | Data | Phase 1 | No |
| DATA-10 | Data lineage and traceability must be supported where required | Data Architecture & Information | Data | Phase 1 | No |
| DATA-11 | Data quality expectations should be defined for critical datasets | Data Architecture & Information | Data | Phase 2 | No |
| APP-01 | Application ownership must be defined | Application Architecture | Application | Phase 1 | Yes |
| APP-02 | Applications must have a defined purpose and scope | Application Architecture | Application | Phase 1 | Yes |
| APP-03 | Application responsibilities must be clearly separated | Application Architecture | Application | Phase 1 | No |
| APP-04 | Configuration must be externalized from application code | Application Architecture | Application | Phase 1 | No |
| APP-05 | Applications must be designed to support change | Application Architecture | Application | Phase 1 | No |
| APP-06 | Application dependencies must be explicit | Application Architecture | Application | Phase 1 | Yes |
| APP-07 | Applications must handle errors and failures predictably | Application Architecture | Application | Phase 1 | No |
| APP-08 | Application logging must support operations and risk management | Application Architecture | Application | Phase 1 | Yes |
| APP-09 | Application lifecycle states must be managed | Application Architecture | Application | Phase 1 | Yes |
| APP-10 | Redundant application capabilities must be evaluated | Application Architecture | Application | Phase 1 | No |

---

## Data Architecture & Information Standards

### DATA-01 — Data ownership and stewardship must be defined

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- All data assets must have clearly identified ownership and stewardship responsibilities.
- Data ownership and stewardship roles must be documented and discoverable.

**Derived from principles**
- **DEA-01** — Treat data as a shared enterprise asset
- **DEA-02** — Ensure data is understandable, discoverable, and traceable

**Where derived**
- **BCBS 239 (Basel Committee)** — Principle 1 (Governance) and Principle 2 (Data Architecture and IT Infrastructure): [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm) (see also [PDF](https://www.bis.org/publ/bcbs239.pdf))
- **ISO/IEC/IEEE 42010:2022** — stakeholder responsibilities, concerns, and traceability in architecture descriptions: [ISO 42010:2022](https://www.iso.org/standard/74393.html)

**Required metadata (minimum)**
- `data_assets.data_owner_org_id` (Required)
- `data_assets.data_steward_org_id` (Required)

**Verification / capture**
- Presence checks for owner/steward fields.

---

### DATA-02 — Data must be classified and handled appropriately

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- All data must be classified according to the organization’s data classification scheme.
- Data handling, storage, transmission, and access must align with its classification.

**Derived from principles**
- **DEA-03** — Align data design with sensitivity and risk
- **SRD-01** — Address security and risk early

**Where derived**
- **ISO/IEC 27002:2022** — information classification and labeling controls: [Control 5.12 (Classification of information)](https://www.isms.online/iso-27002/control-5-12-classification-of-information/), [Control 5.13 (Labelling of information)](https://www.isms.online/iso-27002/control-5-13-labelling-of-information/)
- **NIST SP 800-60 v1r1** — mapping information types to security categories (impact-based categorization): [NIST SP 800-60 v1r1](https://csrc.nist.gov/pubs/sp/800/60/v1/r1/final)

**Required metadata (minimum)**
- `data_assets.classification` (Required)
- `data_assets.pii_flag` (Required)
- `interfaces.data_classification` (Required when an interface carries regulated/sensitive data)

**Verification / capture**
- If `data_assets.pii_flag = Yes`, then `data_assets.classification` cannot be `Public`.

---

### DATA-03 — Authoritative sources of data must be identified

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Authoritative sources for key data elements must be explicitly identified.
- Downstream systems must not redefine or override authoritative data without documented justification.

**Derived from principles**
- **DEA-01** — Treat data as a shared enterprise asset
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived**
- **BCBS 239 (Basel Committee)** — Principle 2 (Data Architecture and IT Infrastructure), including documentation and validation expectations: [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)
- **ISO 8000-61:2016** — data quality management process reference model (supports authoritative data and consistency practices): [ISO 8000-61:2016](https://www.iso.org/standard/63086.html)

**Required metadata (minimum)**
- `data_assets.source_of_truth` (Recommended; Required for “key” data assets)

**Verification / capture**
- Presence check for `source_of_truth` on key data assets.

---

### DATA-04 — Data movement must be intentional and documented

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Movement of data between systems must be intentional, documented, and justified.
- Uncontrolled or ad hoc data replication must be avoided.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **SRD-03** — Make risk explicit and understandable

**Where derived**
- **BCBS 239 (Basel Committee)** — Principle 2 (Data Architecture and IT Infrastructure), emphasizes documented and validated data architecture supporting aggregation and reporting: [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)
- **ISO/IEC/IEEE 42010:2022** — traceability of decisions/concerns via viewpoints and architecture description structure: [ISO 42010:2022](https://www.iso.org/standard/74393.html)

**Required metadata (minimum)**
- `data_assets.lineage_reference` (Recommended)

**Verification / capture**
- Evidence-based check for documentation of movement/replication when applicable.

---

### DATA-05 — Data duplication must be minimized and understood

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Data duplication must be minimized where practical.
- Where duplication is necessary, ownership, synchronization, and reconciliation responsibilities must be clearly defined.

**Derived from principles**
- **SRC-01** — Prefer simplicity over unnecessary complexity
- **DEA-04** — Design for responsible data use over time

**Where derived**
- **ISO 8000-61:2016** — data quality management processes (prevention and control of inconsistency/duplication): [ISO 8000-61:2016](https://www.iso.org/standard/63086.html)
- **BCBS 239 (Basel Committee)** — Principle 2 includes expectations for reconciliation procedures when multiple models/sources exist: [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)

**Required metadata (minimum)**
- `data_assets.source_of_truth` (Recommended)
- `data_assets.lineage_reference` (Recommended)

**Verification / capture**
- If duplication is declared, require documented synchronization/reconciliation ownership (evidence).

---

### DATA-06 — Data structures and definitions must be understandable

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Data structures and key data elements must be defined in a way that is understandable to intended consumers.
- Business meaning should be documented where ambiguity exists.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **BSA-01** — Architecture decisions should support business outcomes

**Where derived**
- **ISO/IEC 11179 (Metadata registries)** — standard approach to data definitions, naming, and metadata registration: [ISO/IEC 11179-31:2023 (example part)](https://www.iso.org/standard/78925.html)
- **ISO/IEC/IEEE 42010:2022** — consistent description of concerns and stakeholder needs (supports “understandable” definitions): [ISO 42010:2022](https://www.iso.org/standard/74393.html)

**Required metadata (minimum)**
- `data_assets.name` (Required)
- `data_assets.description` (Recommended)

**Verification / capture**
- Presence check; optionally enforce minimum description completeness for key data assets.

---

### DATA-07 — Data access must be controlled and appropriate

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Access to data must be granted based on role, purpose, and data classification.
- Access controls must align with security and compliance expectations.

**Derived from principles**
- **SRD-02** — Design with least privilege and clear access boundaries
- **DEA-03** — Align data design with sensitivity and risk

**Where derived**
- **NIST SP 800-53 Rev. 5** — access control and least privilege (e.g., AC-2 Account Management, AC-6 Least Privilege): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **ISO/IEC 27002:2022** — access control, identity management, and access rights: [Control 5.15 (Access control)](https://www.isms.online/iso-27002/control-5-15-access-control/), [Control 5.16 (Identity management)](https://www.isms.online/iso-27002/control-5-16-identity-management/), [Control 5.18 (Access rights)](https://www.isms.online/iso-27002/control-5-18-access-rights/)

**Required metadata (minimum)**
- `data_assets.classification` (Required)
- `data_assets.control_ids` (Recommended for regulated/sensitive data)

**Verification / capture**
- If classification indicates regulated/sensitive data, require linked controls (and/or evidence of access control policy).

---

### DATA-08 — Data retention and disposal must be managed

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Data retention and disposal must align with regulatory, legal, and business requirements.
- Data must not be retained longer than necessary without documented justification.

**Derived from principles**
- **DEA-04** — Design for responsible data use over time
- **SRD-01** — Address security and risk early

**Where derived**
- **ISO 15489-1:2016** — records management concepts and principles (retention/disposition responsibilities): [ISO 15489-1:2016](https://www.iso.org/standard/62542.html)
- **ISO/IEC 27002:2022** — deletion/disposal control: [Control 8.10 (Information deletion)](https://isms.online/iso-27002/control-8-10-information-deletion)
- **NIST SP 800-53 Rev. 5** — media sanitization prior to disposal/reuse (MP-6): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)

**Required metadata (minimum)**
- `data_assets.governance_policy_ids` (Recommended)

**Verification / capture**
- Evidence-based: retention/disposal policy reference for regulated datasets.

---

### DATA-09 — Analytical and operational data uses must be delineated

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Operational and analytical data uses must be intentionally delineated where scale, performance, or risk considerations require it.
- Architectures must avoid unintended operational impact from analytical workloads.

**Derived from principles**
- **SRO-01** — Design for sustainable scale
- **SRO-02** — Expect failure and design for recovery

**Where derived**
- **BCBS 239 (Basel Committee)** — Principle 2 (Data Architecture and IT Infrastructure) expects architecture that supports reporting/aggregation under stress, including validation and documentation: [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)

**Verification / capture**
- Evidence-based: documented workload isolation approach when analytics touches operational stores.

---

### DATA-10 — Data lineage and traceability must be supported where required

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- For critical data, lineage and traceability must be supported to enable audit, investigation, and impact analysis.
- Lineage expectations must align with data criticality and risk.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **SRD-03** — Make risk explicit and understandable

**Where derived**
- **BCBS 239 (Basel Committee)** — risk data aggregation/reporting principles rely on strong data governance and architecture, and explicitly name Principle 1 (Governance) and Principle 2 (Data Architecture and IT Infrastructure): [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)
- **ISO/IEC/IEEE 42010:2022** — traceability of decisions/concerns via architecture description structure: [ISO 42010:2022](https://www.iso.org/standard/74393.html)
- **ISO 8000-61:2016** — data quality management practices that support traceability and consistency: [ISO 8000-61:2016](https://www.iso.org/standard/63086.html)

**Required metadata (minimum)**
- `data_assets.lineage_reference` (Recommended; Required for critical data assets)

**Verification / capture**
- Presence check on critical datasets; evidence-based for lineage artifacts if needed.

---

### DATA-11 — Data quality expectations should be defined for critical datasets

- **Domain**: Data Architecture & Information  
- **TOGAF domain**: Data Architecture  
- **Phase**: Phase 2  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- For critical datasets, data quality expectations should be defined and monitored (e.g., completeness, accuracy, timeliness) appropriate to intended use.

**Derived from principles**
- **DEA-02** — Ensure data is understandable, discoverable, and traceable
- **DEA-04** — Design for responsible data use over time

**Where derived**
- **ISO 8000-61:2016** — data quality management process reference model (quality planning, measurement, improvement): [ISO 8000-61:2016](https://www.iso.org/standard/63086.html)
- **BCBS 239 (Basel Committee)** — Principle 2 (Data Architecture and IT Infrastructure) supports scalable data management capabilities (including quality management expectations in practice): [BCBS 239 (HTML)](https://www.bis.org/publ/bcbs239.htm)

**Verification / capture**
- Evidence-based: defined quality expectations and monitoring exist for critical datasets.

---

## Application Architecture Standards

### APP-01 — Application ownership must be defined

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Every application must have a clearly identified owning team or role responsible for its lifecycle, architectural decisions, and operational support.
- Application ownership must be documented and discoverable.

**Derived from principles**
- **BSA-04** — Align architecture to how the organization operates

**Where derived**
- **TOGAF** — architecture governance and compliance (ownership/accountability expectations are enforced via compliance reviews): [TOGAF Architecture Compliance (Chapter 48)](https://pubs.opengroup.org/architecture/togaf91-doc/m/chap48.html)
- **ISO/IEC/IEEE 42010:2022** — stakeholder responsibility and traceability in architecture descriptions: [ISO 42010:2022](https://www.iso.org/standard/74393.html)

**Required metadata (minimum)**
- `systems.owner_org_id` (Required)

**Verification / capture**
- Presence check for system owner.

---

### APP-02 — Applications must have a defined purpose and scope

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Applications must have a clearly articulated business purpose and defined scope.
- Applications must not duplicate existing capabilities without documented justification.

**Derived from principles**
- **BSA-01** — Architecture decisions should support business outcomes
- **SRC-02** — Reuse before building new capabilities

**Where derived**
- **TOGAF** — architecture principles format (statement/rationale/implications) supports making “purpose and scope” explicit and reviewable: [TOGAF Architecture Principles (Chapter 23)](https://pubs.opengroup.org/architecture/togaf91-doc/arch/chap23.html)
- **TOGAF** — capability-based planning (business-driven planning to align initiatives to outcomes/capabilities): [TOGAF capability-based planning (TOGAF 9.1 guide)](https://coe.qualiware.com/resources/togaf/9-1/part3-admguide/capability-based-planning)

**Required metadata (minimum)**
- `systems.description` (Recommended; Required for new systems)

**Verification / capture**
- Presence check for purpose/scope description; evidence-based check for duplication assessment if overlap is detected.

---

### APP-03 — Application responsibilities must be clearly separated

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Application designs must separate responsibilities to avoid tightly coupled or monolithic behavior where it is not intentional.
- Changes in one area of functionality should not unnecessarily impact unrelated areas.

**Derived from principles**
- **SRC-01** — Prefer simplicity over unnecessary complexity
- **SRO-02** — Expect failure and design for recovery

**Where derived**
- **ISO/IEC/IEEE 42010:2022** — separation of concerns through viewpoints and explicit stakeholder concerns: [ISO 42010:2022](https://www.iso.org/standard/74393.html)
- **NIST SP 800-53 Rev. 5** — separation of user functionality from system management functions (SC-2): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)

**Verification / capture**
- Evidence-based: architectural description and/or component boundaries for materially changed systems.

---

### APP-04 — Configuration must be externalized from application code

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Environment-specific configuration values must be separated from application logic.
- Sensitive configuration values must be handled in accordance with security and data handling expectations.

**Derived from principles**
- **SRD-01** — Address security and risk early
- **SRO-04** — Prefer automation over manual intervention

**Where derived**
- **NIST SP 800-53 Rev. 5** — secure configuration and authenticator management (CM-6, IA-5): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **ISO/IEC 27002:2022** — configuration management control: [Control 8.9 (Configuration management)](https://www.isms.online/iso-27002/control-8-9-configuration-management/)

**Verification / capture**
- Evidence-based: secrets/config management approach documented (e.g., vault, parameter store, etc.).

---

### APP-05 — Applications must be designed to support change

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Applications must be designed to accommodate expected changes without requiring significant rework or redesign.
- Design choices should favor approaches that reduce downstream impact when requirements evolve.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **SRC-03** — Favor consistent approaches across the enterprise

**Where derived**
- **TOGAF** — architecture compliance and governance (drives architecture decisions that anticipate change and prevent unmanaged divergence): [TOGAF Architecture Compliance (Chapter 48)](https://pubs.opengroup.org/architecture/togaf91-doc/m/chap48.html)

**Verification / capture**
- Evidence-based: change impact narrative for major changes; reuse of patterns where applicable.

---

### APP-06 — Application dependencies must be explicit

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Dependencies on other applications, services, or platforms must be intentionally identified and documented.
- Implicit or hidden dependencies must be avoided.

**Derived from principles**
- **SRC-03** — Favor consistent approaches across the enterprise
- **SRD-03** — Make risk explicit and understandable

**Where derived**
- **ISO/IEC/IEEE 42010:2022** — architecture description requires explicit stakeholders/concerns and traceability, which depends on making dependencies visible: [ISO 42010:2022](https://www.iso.org/standard/74393.html)
- **NIST SP 800-53 Rev. 5** — document system dependencies and external services (PL-2 System Security and Privacy Plans; SA-9 External System Services): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **NIST SP 800-161r1** — supply chain risk management practices (identify/manage third-party dependencies): [NIST SP 800-161r1](https://csrc.nist.gov/pubs/sp/800/161/r1/final)

**Required metadata (minimum)**
- `systems.platform_service_dependencies` (Recommended)
- `interfaces.from_system` / `interfaces.to_system` (Required for declared integrations)

**Verification / capture**
- Presence check for declared dependencies where integrations exist; evidence-based for additional dependencies.

---

### APP-07 — Applications must handle errors and failures predictably

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- Applications must handle error conditions and failures in a controlled and predictable manner.
- Failure handling must not expose sensitive information or cause cascading failures.

**Derived from principles**
- **SRO-02** — Expect failure and design for recovery
- **SRD-03** — Make risk explicit and understandable

**Where derived**
- **NIST SP 800-53 Rev. 5** — error handling should avoid revealing exploitable information (SI-11): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **OWASP ASVS** — application error handling and logging requirements (V7.4 Error Handling): [OWASP ASVS V7](https://owasp-aasvs4.readthedocs.io/en/latest/V7.html)

**Verification / capture**
- Evidence-based: error handling approach documented for critical interfaces / systems.

---

### APP-08 — Application logging must support operations and risk management

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Applications must generate sufficient logging to support monitoring, troubleshooting, audit, and incident response.
- Logging must be appropriate to the sensitivity and criticality of the application.

**Derived from principles**
- **SRO-03** — Make operability a first-class concern
- **SRD-03** — Make risk explicit and understandable

**Where derived**
- **NIST SP 800-92** — log management program guidance: [NIST SP 800-92](https://csrc.nist.gov/pubs/sp/800/92/final)
- **NIST SP 800-53 Rev. 5** — event logging and audit review (AU-2, AU-6): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **ISO/IEC 27002:2022** — logging and monitoring controls: [Control 8.15 (Logging)](https://www.isms.online/iso-27002/control-8-15-logging/), [Control 8.16 (Monitoring activities)](https://www.isms.online/iso-27002/control-8-16-monitoring-activities/)
- **OWASP ASVS** — log content/protection and error handling requirements (V7): [OWASP ASVS V7](https://owasp-aasvs4.readthedocs.io/en/latest/V7.html)

**Verification / capture**
- Evidence-based: logging/monitoring artifacts exist for critical applications.

---

### APP-09 — Application lifecycle states must be managed

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: Yes  
- **Default severity**: HIGH  

**Standard statement(s)**
- Applications must have clearly defined lifecycle states, including active use, maintenance, and retirement.
- Lifecycle decisions must consider operational, risk, and business impacts.

**Derived from principles**
- **BSA-03** — Make trade-offs explicit
- **DEA-04** — Design for responsible data use over time

**Where derived**
- **ISO/IEC 19770-1:2017** — IT asset management across the full lifecycle (acquisition through retirement/disposal): [ISO/IEC 19770-1:2017](https://www.iso.org/standard/68531.html)
- **NIST SP 800-53 Rev. 5** — developer configuration management across lifecycle phases including operation and disposal (SA-10): [NIST SP 800-53 Rev. 5 (landing page)](https://csrc.nist.gov/pubs/sp/800/53/r5/fpd)
- **ISO/IEC 27002:2022** — information deletion control (supports retirement/decommissioning hygiene): [Control 8.10 (Information deletion)](https://isms.online/iso-27002/control-8-10-information-deletion)

**Required metadata (minimum)**
- `systems.status` (Required)
- `systems.last_reviewed` (Recommended)

**Verification / capture**
- Presence check for lifecycle status; governance freshness check for stale records.

---

### APP-10 — Redundant application capabilities must be evaluated

- **Domain**: Application Architecture  
- **TOGAF domain**: Application Architecture  
- **Phase**: Phase 1  
- **Fast path gate**: No  
- **Default severity**: MEDIUM  

**Standard statement(s)**
- New applications or significant enhancements must be evaluated for overlap with existing capabilities.
- Where overlap exists, reuse or consolidation should be considered.

**Derived from principles**
- **BSA-02** — Prefer enterprise value over local optimization
- **SRC-02** — Reuse before building new capabilities

**Where derived**
- **TOGAF** — capability-based planning aligns investments to business capabilities (helps prevent redundant capability builds): [TOGAF capability-based planning (TOGAF 9.1 guide)](https://coe.qualiware.com/resources/togaf/9-1/part3-admguide/capability-based-planning)

**Verification / capture**
- Evidence-based: overlap assessment recorded when introducing new apps/major enhancements.

