---
standard_id: APP-02
title: "Applications must have a defined purpose and scope"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-01, SRC-02]
reference_ids: [TOGAF10-PRINCIPLES, TOGAF10-EA-GOV, COBIT2019-APO03, COBIT2019-BAI03, ITIL4-ARCH]
required_fields: [systems.description]
evidence_types: [Link, Attestation]
verification_summary: "Require purpose/scope description; overlap assessment evidence when applicable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-02.v1}}
## 1. Standard Statements

- Purpose and scope must be documented in `systems.description` and maintained when scope changes.
- Purpose and scope boundaries must be clear enough that teams can determine what belongs inside the application and what does not.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when new applications are proposed or registered, or when existing applications undergo significant scope change.

This standard exists to operationalize the following architectural principles:

- BSA-01 — Architecture decisions should support business outcomes
- SRC-02 — Reuse before building new capabilities

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The ServiceNow ITSM application has a documented purpose ("manage incidents, problems, and service requests") and scope ("IT operations workflows and approvals; excludes HR case management and enterprise analytics"). Teams can quickly determine whether a new requirement belongs in ServiceNow or should be routed to another application because the scope boundary is explicit and current.

**Non-Compliant Example:** A team extends ServiceNow to build custom HR case workflows and financial reporting dashboards without documenting the scope change. Over time, stakeholders disagree on whether the platform is intended for IT operations only or broader enterprise workflow use. Ownership and roadmap decisions become confused because the application boundary is no longer clear.

## 3. Applicability

This standard applies to all applications in the enterprise portfolio. It applies when: new applications are proposed or registered; or existing applications undergo significant scope change. Compliance is required at intake for eligible changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require purpose/scope description that is sufficient to explain intended use and boundary

### Required metadata fields

- `systems.description`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-PRINCIPLES** (TOGAF) -- Architecture Principles -- Defines architecture principles and the standard structure (name/statement/rationale/implications) used to make governance reviewable and durable.
- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **COBIT2019-BAI03** (COBIT) -- BAI03 Managed Solutions Identification and Build -- Manages solution design, development, and testing aligned with requirements and architecture; supports separation of concerns, error handling, and security testing.
- **ITIL4-ARCH** (ITIL) -- Architecture Management practice -- Provides an understanding of all elements of the enterprise and how they interrelate; supports EA governance, standards management, and decision recording.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-01
- SRC-02

#### 5.2.2 Related Standard

APP-01, APP-05, APP-06, APP-10, GOV-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
