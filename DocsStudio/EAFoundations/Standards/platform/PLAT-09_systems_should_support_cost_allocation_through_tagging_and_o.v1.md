---
standard_id: PLAT-09
title: "Systems should support cost allocation through tagging and ownership metadata"
domain: "Platform Infrastructure & Hosting"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
is_key_control: false
severity: LOW
status: Deferred
version: v1.0
owner: EA
derived_principles: [BSA-02]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO03, COBIT2019-BAI09]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Tagging conventions applied for cost-bearing assets"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.plat-09.v1}}
## 1. Standard Statements

- Cost allocation tags and ownership metadata must be applied consistently to systems; tagging schema must be defined.
- Tagging compliance must be enforced for shared infrastructure; non-compliance must be remediated or justified.

## 2. Purpose

### 2.1 Understanding This Standard

Platform Infrastructure & Hosting standards establish expectations for hosting, configuration, and platform dependencies.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- BSA-02 — Prefer enterprise value over local optimization

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** Cloud resources are tagged with cost_center, owner, and project. Cost reports show spend by team. A budget overrun is traced to a specific project. Chargeback is automated. Tagging conventions are enforced at provisioning. Evidence supports cost governance.

**Non-Compliant Example:** Resources have no consistent tags. Cost reports show only cloud provider totals. A team cannot determine their spend. Optimization efforts lack data. Unused resources remain because no cost allocation exists to drive accountability.

## 3. Applicability

This standard applies to hosted systems and platform resources that incur shared infrastructure cost. It applies when resources are provisioned, tagged, moved, or reviewed for cost governance.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Tagging conventions applied for cost-bearing assets

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **COBIT2019-BAI09** (COBIT) -- BAI09 Managed Assets -- Manages IT assets throughout their lifecycle from acquisition to disposal; supports ownership, inventory, dependency tracking, and retirement.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-02

#### 5.2.2 Related Standard

APP-01, APP-09, PLAT-01, GOV-10, VEND-01

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
