---
standard_id: GOV-08
title: "Significant decisions should be recorded and discoverable"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03, DEA-02]
reference_ids: [ISO42010-2022, TOGAF10-PRINCIPLES, COBIT2019-APO03, ITIL4-ARCH, NISTCSF2-GV.OC, ISO38500-2024]
required_fields: []
evidence_types: [Link]
verification_summary: "Decision record exists for major changes"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-08.v1}}
## 1. Standard Statements

- Significant architecture decisions must be recorded with decision, rationale, trade-offs, and impacted systems.
- Decision records must be discoverable and linked to the systems and standards they affect.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when significant architecture decisions are made, systems or standards are modified based on a decision, or decision records are linked to assets during catalog updates.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit
- DEA-02 — Ensure data is understandable, discoverable, and traceable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The platform team documents an ADR for choosing a managed message queue over self-hosted: decision, rationale (reduced ops burden, SLA guarantees), trade-offs (vendor lock-in, cost), and impacted systems (order-processing, inventory-sync). The ADR is linked to the application records in the EA catalog. Six months later, a new engineer can find the ADR when considering a change and understands why the current approach was chosen.

**Non-Compliant Example:** A critical decision to outsource customer data processing to a third-party was made in a series of meetings; no formal record exists. When a compliance audit asks why PII is processed by an external vendor, the original architects have left. The organization cannot produce a documented rationale, trade-off analysis, or approval trail. Remediation is required to reconstruct and document the decision.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: significant architecture decisions are made; systems or standards are modified based on a decision; or decision records are linked to assets during catalog updates.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Decision record exists for major changes

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **TOGAF10-PRINCIPLES** (TOGAF) -- Architecture Principles -- Defines architecture principles and the standard structure (name/statement/rationale/implications) used to make governance reviewable and durable.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **ITIL4-ARCH** (ITIL) -- Architecture Management practice -- Provides an understanding of all elements of the enterprise and how they interrelate; supports EA governance, standards management, and decision recording.
- **NISTCSF2-GV.OC** (NIST) -- GV.OC — Organizational Context -- Understanding the organization's mission, stakeholder expectations, and dependencies to inform risk management decisions; supports governance context and standards ownership.
- **ISO38500-2024** (ISO) -- ISO/IEC 38500:2024 -- Provides principles for effective, efficient, and acceptable use of IT; establishes a framework for governance of IT covering evaluation, direction, and monitoring.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03
- DEA-02

#### 5.2.2 Related Standard

GOV-01, GOV-04, GOV-05, GOV-09, GOV-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
