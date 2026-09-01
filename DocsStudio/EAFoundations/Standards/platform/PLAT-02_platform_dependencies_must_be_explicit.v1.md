---
standard_id: PLAT-02
title: "Platform dependencies must be explicit"
domain: "Platform Infrastructure & Hosting"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-03, SRD-03]
reference_ids: [ISO42010-2022, NIST800-53r5-PL-2, COBIT2019-BAI09, ITIL4-ITAM, NISTCSF2-ID.AM]
required_fields: [systems.platform_service_dependencies]
evidence_types: [None]
verification_summary: "Presence check for critical tiers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.plat-02.v1}}
## 1. Standard Statements

- Critical platform service dependencies must be declared in the systems catalog; declarations must be complete.
- Dependency changes must be communicated to dependent teams and reflected in the catalog before deployment.

## 2. Purpose

### 2.1 Understanding This Standard

Platform Infrastructure & Hosting standards establish expectations for hosting, configuration, and platform dependencies.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The order service declares dependencies on the message queue, database, and identity provider in the systems catalog. When the message queue is upgraded, dependent teams are notified. Impact analysis identifies affected systems. A platform change does not surprise consumers.

**Non-Compliant Example:** A system relies on a shared cache but does not declare it. The cache is retired as unused. The system fails in production. No impact analysis was possible because the dependency was undocumented. Remediation requires emergency rollback.

## 3. Applicability

This standard applies to systems that depend on shared platform services and infrastructure components. It applies when dependencies are introduced, changed, or retired.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence check for critical tiers

### Required metadata fields

- `systems.platform_service_dependencies`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **NIST800-53r5-PL-2** (NIST) -- PL-2 System Security and Privacy Plans -- Requires security/privacy plans that describe system context and dependencies and align with enterprise architecture; supports explicit purpose/scope and dependency documentation.
- **COBIT2019-BAI09** (COBIT) -- BAI09 Managed Assets -- Manages IT assets throughout their lifecycle from acquisition to disposal; supports ownership, inventory, dependency tracking, and retirement.
- **ITIL4-ITAM** (ITIL) -- IT Asset Management practice -- Plans and manages the lifecycle of IT assets to maximize value and control cost and risk; supports ownership, inventory, lifecycle states, and retirement.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03
- SRD-03

#### 5.2.2 Related Standard

APP-06, INT-01, OPS-09, PLAT-01, VEND-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
