---
standard_id: APP-10
title: "Redundant application capabilities must be evaluated"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [BSA-02, SRC-02]
reference_ids: [TOGAF10-EA-GOV, COBIT2019-APO03, COBIT2019-BAI09, ITIL4-ITAM, NISTCSF2-ID.AM]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Require overlap assessment evidence for new/major apps"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-10.v1}}
## 1. Standard Statements

- Overlap assessment evidence must be produced for new or major applications before build or procurement.
- Reuse or consolidation decisions must be documented with rationale when overlap is identified.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when changes are submitted or records are updated.

This standard exists to operationalize the following architectural principles:

- BSA-02 — Prefer enterprise value over local optimization
- SRC-02 — Reuse before building new capabilities

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** Before building a new reporting tool, the team documents overlap with existing BI and analytics platforms. The assessment justifies a new build only for a specific use case not covered by existing tools. A consolidation plan is documented for the overlapping portion.

**Non-Compliant Example:** A team builds a "customer lookup" service without checking the catalog. Three similar services already exist. The new service adds another integration point for downstream consumers. Maintenance burden increases without clear business benefit.

## 3. Applicability

This standard applies when new applications are proposed or major applications undergo significant scope expansion. It applies at intake for architecture review. Compliance requires overlap assessment evidence before permitting new or major application builds.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require overlap assessment evidence for new/major apps

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **TOGAF10-EA-GOV** (TOGAF) -- EA Capability & Governance — Architecture Compliance -- Describes architecture compliance reviews and levels of conformance within EA capability and governance; basis for key-control gating vs permitting.
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **COBIT2019-BAI09** (COBIT) -- BAI09 Managed Assets -- Manages IT assets throughout their lifecycle from acquisition to disposal; supports ownership, inventory, dependency tracking, and retirement.
- **ITIL4-ITAM** (ITIL) -- IT Asset Management practice -- Plans and manages the lifecycle of IT assets to maximize value and control cost and risk; supports ownership, inventory, lifecycle states, and retirement.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- BSA-02
- SRC-02

#### 5.2.2 Related Standard

APP-02, APP-05, APP-06, APP-09, GOV-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
