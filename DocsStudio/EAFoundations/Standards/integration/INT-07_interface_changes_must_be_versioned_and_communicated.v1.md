---
standard_id: INT-07
title: "Interface changes must be versioned and communicated"
domain: "Integration & Interface"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03, SRC-03]
reference_ids: [TOGAF10-EA-GOV, ISO42010-2022, COBIT2019-BAI06, ITIL4-CHG]
required_fields: [interfaces.description]
evidence_types: [Link, Attestation]
verification_summary: "Evidence of versioning/deprecation plan for breaking changes"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-07.v1}}
## 1. Standard Statements

- Interface changes must be versioned; change notifications must be communicated to consumers before deployment.
- Breaking changes require a documented migration plan and deprecation window; consumers must be identified and notified.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit
- SRC-03 — Favor consistent approaches across the enterprise

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The Order API moves from v1 to v2 with a 6-month deprecation window. Consumers receive notification and migration guidance. The v1 endpoint remains available until the window closes. Breaking changes are documented in the changelog. No consumer is surprised by the change.

**Non-Compliant Example:** A provider changes a response schema without versioning. Five consumer applications break in production. No deprecation notice was given. The provider must revert and coordinate a controlled rollout. Downtime and customer impact could have been avoided with versioning and communication.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence of versioning/deprecation plan for breaking changes

### Required metadata fields

- `interfaces.description`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-BAI06** (COBIT) -- BAI06 Managed IT Changes -- Manages all IT changes in a controlled manner to minimize disruption; supports change enablement, versioning, and release governance.
- **ITIL4-CHG** (ITIL) -- Change Enablement practice -- Maximizes successful service and product changes by managing risk, authorizing changes, and managing the change schedule; supports change governance and standards evaluation.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03
- SRC-03

#### 5.2.2 Related Standard

INT-08, INT-12, GOV-05, GOV-08, APP-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
