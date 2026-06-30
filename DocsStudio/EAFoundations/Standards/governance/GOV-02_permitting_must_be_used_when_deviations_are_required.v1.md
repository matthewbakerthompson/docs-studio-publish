---
standard_id: GOV-02
title: "Permitting must be used when deviations are required"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO03, ITIL4-ARCH, ITIL4-CHG, NISTCSF2-GV.RM, ISO38500-2024]
required_fields: []
evidence_types: [ReferenceId]
verification_summary: "Permit record exists when required; waiver recorded if used"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-02.v1}}
## 1. Standard Statements

- Changes that fail gating standards must be routed to ARB permitting before proceeding.
- Permitting decisions must be documented with rationale, conditions, and remediation timelines; records must be retained.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A team's change fails the hosting declaration gate because the target platform is not yet in the catalog. The change is routed to the ARB. A permit is issued with rationale, a condition to update the catalog within 30 days, and a remediation date. The permit record is linked to the change ticket.

**Non-Compliant Example:** A team bypasses intake when their change fails a gate. They deploy anyway, assuming the gap is minor. During an audit, the deviation is discovered with no permit record. The change must be retroactively reviewed, and the team may need to remediate or roll back.

## 3. Applicability

This standard applies when changes fail fast-path gates or require deviation from standards. It applies at the point of standards evaluation when a change is routed to permitting. Compliance is required before any permitted deviation proceeds.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Permit record exists when required; waiver recorded if used

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for fast-path gating vs permitting.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **ITIL4-ARCH** (ITIL) -- Architecture Management practice -- Provides an understanding of all elements of the enterprise and how they interrelate; supports EA governance, standards management, and decision recording.
- **ITIL4-CHG** (ITIL) -- Change Enablement practice -- Maximizes successful service and product changes by managing risk, authorizing changes, and managing the change schedule; supports change governance and standards evaluation.
- **NISTCSF2-GV.RM** (NIST) -- GV.RM — Risk Management Strategy -- Establishes and communicates the organization's risk management priorities, constraints, and appetite; supports permitting, waivers, and risk-based gating.
- **ISO38500-2024** (ISO) -- ISO/IEC 38500:2024 -- Provides principles for effective, efficient, and acceptable use of IT; establishes a framework for governance of IT covering evaluation, direction, and monitoring.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03

#### 5.2.2 Related Standard

GOV-01, GOV-03, GOV-04, GOV-11, SEC-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
