---
standard_id: APP-06
title: "Application dependencies must be explicit"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-03, SRD-03]
reference_ids: [ISO42010-2022, NIST800-53r5-SA-9, NIST800-161r1, COBIT2019-BAI09, ITIL4-ITAM, NISTCSF2-ID.AM, NISTCSF2-GV.SC]
required_fields: [systems.platform_service_dependencies, interfaces.from_system, interfaces.to_system]
evidence_types: [None]
verification_summary: "Require declared dependencies when integrations exist"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-06.v1}}
## 1. Standard Statements

- Platform and integration dependencies must be declared in the systems catalog and interface records.
- Dependency changes must be communicated to affected teams and reflected in the catalog before deployment.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when new applications are registered, existing applications add integrations, or dependency records are updated.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The order service declares its dependencies in the systems catalog: Customer API, Inventory API, Payment Gateway, and message queue. Interface records document each integration. When the Payment Gateway is upgraded, the dependency graph shows which systems are affected. Retirement planning can proceed with full visibility.

**Non-Compliant Example:** A reporting tool calls five internal APIs and a third-party service, but none are documented. When one API is deprecated, the report fails in production. No one knows which systems to notify. Migration planning is guesswork.

## 3. Applicability

This standard applies to all applications with integrations or platform dependencies. It applies when: new applications are registered; existing applications add integrations; or dependency records are updated. Compliance is required at intake for fast-path changes that touch integrations.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require declared dependencies when integrations exist

### Required metadata fields

- `systems.platform_service_dependencies`
- `interfaces.from_system`
- `interfaces.to_system`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **NIST800-53r5-SA-9** (NIST) -- SA-9 External System Services -- Requires external service providers meet security requirements; define roles/responsibilities and continuous monitoring.
- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **COBIT2019-BAI09** (COBIT) -- BAI09 Managed Assets -- Manages IT assets throughout their lifecycle from acquisition to disposal; supports ownership, inventory, dependency tracking, and retirement.
- **ITIL4-ITAM** (ITIL) -- IT Asset Management practice -- Plans and manages the lifecycle of IT assets to maximize value and control cost and risk; supports ownership, inventory, lifecycle states, and retirement.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03
- SRD-03

#### 5.2.2 Related Standard

APP-01, INT-01, INT-02, PLAT-02, VEND-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
