---
standard_id: GOV-07
title: "Fast-path eligible work should prefer approved patterns"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-03, SRC-01]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO03, ITIL4-ARCH]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Pattern/blueprint referenced for eligible changes when applicable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-07.v1}}
## 1. Standard Statements

- Approved patterns must be consulted for common solution types; pattern use or deviation must be recorded at intake.
- Deviations from approved patterns must be justified and documented; justification must be retained for review.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when fast-path eligible changes are submitted, new patterns or blueprints are published, or teams deviate from an available approved pattern.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise
- SRC-01 — Prefer simplicity over unnecessary complexity

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A team deploying a new REST API for order processing uses the approved "API Gateway + Backend Service" pattern from the EA pattern library. The change request links to the pattern and attests that the implementation follows it. The change qualifies for fast-path and is approved without full permitting. When a team later needs a WebSocket-based real-time feed that has no approved pattern, they document the deviation rationale and undergo permitting.

**Non-Compliant Example:** A team builds a custom event-driven integration between the CRM and billing system without checking for an approved pattern. An approved "Event-Driven Integration" pattern exists and would have addressed retry, idempotency, and observability. The custom implementation omits idempotency checks, causing duplicate billing entries. The change required permitting; the deviation from the pattern was not documented.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: fast-path eligible changes are submitted; new patterns or blueprints are published; or teams deviate from an available approved pattern.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Pattern/blueprint referenced for eligible changes when applicable

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for fast-path gating vs permitting.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **ITIL4-ARCH** (ITIL) -- Architecture Management practice -- Provides an understanding of all elements of the enterprise and how they interrelate; supports EA governance, standards management, and decision recording.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03
- SRC-01

#### 5.2.2 Related Standard

GOV-01, GOV-02, GOV-06, GOV-08, GOV-09

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
