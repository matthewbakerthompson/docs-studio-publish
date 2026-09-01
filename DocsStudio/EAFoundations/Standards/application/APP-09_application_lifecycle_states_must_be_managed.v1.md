---
standard_id: APP-09
title: "Application lifecycle states must be managed"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-03, DEA-04]
reference_ids: [ISO19770-1-2017, NIST800-53r5-SA-10, ISO27002-2022-8.10, COBIT2019-BAI09, ITIL4-ITAM, NISTCSF2-ID.AM]
required_fields: [systems.status, systems.last_reviewed]
evidence_types: [None]
verification_summary: "Presence check for lifecycle status; freshness check for stale records"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-09.v1}}
## 1. Standard Statements

- Lifecycle status must be recorded in `systems.status`; `systems.last_reviewed` must be maintained.
- Retirement and maintenance decisions must document operational, risk, and business impact assessments.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when new applications are registered, existing applications undergo lifecycle transitions, or portfolio reviews occur.

This standard exists to operationalize the following architectural principles:

- BSA-03 — Make trade-offs explicit
- DEA-04 — Design for responsible data use over time

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The legacy CRM is marked "maintenance" with a documented owner and last review date. The retirement plan is documented with data migration and decommission steps. Stakeholders know support expectations and timeline. New projects can assess whether to depend on it.

**Non-Compliant Example:** A deprecated system has no lifecycle state. Teams assume it is retired; others still depend on it. When it fails, no one knows who owns it. Retirement planning cannot proceed because dependencies are unknown.

## 3. Applicability

This standard applies to all applications in the enterprise portfolio. It applies when: new applications are registered; existing applications undergo lifecycle transitions; or portfolio reviews occur. Compliance is required for systems in the catalog; stale records are flagged during review.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence check for lifecycle status; freshness check for stale records

### Required metadata fields

- `systems.status`
- `systems.last_reviewed`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO19770-1-2017** (ISO) -- ISO/IEC 19770-1:2017 -- IT asset lifecycle management (acquisition through retirement/disposal); supports APP-09 lifecycle management expectations.
- **NIST800-53r5-SA-10** (NIST) -- SA-10 Developer Configuration Management -- Requires configuration management across lifecycle phases (design through disposal) and tracking authorized changes.
- **ISO27002-2022-8.10** (ISO) -- Control 8.10 (Information deletion) -- Deletion/disposal expectations; supports DATA-08 and APP-09.
- **COBIT2019-BAI09** (COBIT) -- BAI09 Managed Assets -- Manages IT assets throughout their lifecycle from acquisition to disposal; supports ownership, inventory, dependency tracking, and retirement.
- **ITIL4-ITAM** (ITIL) -- IT Asset Management practice -- Plans and manages the lifecycle of IT assets to maximize value and control cost and risk; supports ownership, inventory, lifecycle states, and retirement.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-03
- DEA-04

#### 5.2.2 Related Standard

APP-01, APP-10, INT-12, GOV-10, VEND-05

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
