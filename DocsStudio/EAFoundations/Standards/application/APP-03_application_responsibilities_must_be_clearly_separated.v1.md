---
standard_id: APP-03
title: "Application responsibilities must be clearly separated"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-01, SRO-02]
reference_ids: [ISO42010-2022, NIST800-53r5-SC-2, COBIT2019-APO03, COBIT2019-BAI03]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Require architecture description for material changes"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-03.v1}}
## 1. Standard Statements

- Responsibility boundaries must be documented in architecture descriptions for material changes.
- Boundaries must be discoverable in the systems catalog to support change impact analysis.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- SRC-01 — Prefer simplicity over unnecessary complexity
- SRO-02 — Expect failure and design for recovery

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The Customer Portal is documented as responsible for "user authentication, profile display, and preference management" only. Payment processing and order history are delegated to separate services with explicit interfaces. A change to payment logic does not require touching the portal; teams can work in parallel with clear boundaries.

**Non-Compliant Example:** A single application handles user management, billing, inventory, and reporting. A bug fix in billing requires deploying the entire stack. Ownership is contested because multiple teams touch the codebase. Changes cascade unpredictably across unrelated features.

## 3. Applicability

This standard applies to all applications, especially when material changes introduce new responsibilities or blur existing boundaries. It applies at architecture review for new applications and significant refactors. Compliance is assessed during permitting for changes routed to permitting.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require architecture description for material changes

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **NIST800-53r5-SC-2** (NIST) -- SC-2 Separation of System and User Functionality -- Separates user-facing from system management functions; supports responsibility separation and safer admin boundaries.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **COBIT2019-BAI03** (COBIT) -- BAI03 Managed Solutions Identification and Build -- Manages solution design, development, and testing aligned with requirements and architecture; supports separation of concerns, error handling, and security testing.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-01
- SRO-02

#### 5.2.2 Related Standard

APP-04, APP-05, APP-06, APP-07, INT-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
