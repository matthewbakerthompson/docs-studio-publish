---
standard_id: GOV-09
title: "Standards evaluation should be packaged by change type"
domain: "Governance / Risk"
togaf_domain: "Business Architecture"
phase: "Phase 2"
is_key_control: false
severity: LOW
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-01, SRO-04]
reference_ids: [COBIT2019-APO03, ITIL4-CHG, NISTCSF2-GV.OC]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Evaluation templates/packs exist and are used"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.gov-09.v1}}
## 1. Standard Statements

- Evaluation checklists must be packaged by change type; each change type must have a defined evaluation scope.
- Change type packaging must be reviewed on a defined cadence to reflect evolving risk and delivery patterns.

## 2. Purpose

### 2.1 Understanding This Standard

Governance / Risk standards establish expectations for how eligible changes are evaluated, permitted, and governed.

Teams encounter this standard when new evaluation packs or templates are created, change types are defined or revised, or packs are updated to reflect new standards or risk profiles.

This standard exists to operationalize the following architectural principles:

- SRC-01 — Prefer simplicity over unnecessary complexity
- SRO-04 — Prefer automation over manual intervention

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** EA maintains evaluation packs for "New Microservice," "New Integration," "Database Schema Change," and "Infrastructure Provisioning." A team deploying a new payment API uses the "New Microservice" pack, which includes 12 targeted checks (ownership, logging, secrets, etc.) instead of 80+ standards. The pack is reviewed annually; last year, "secrets management" was elevated based on a pattern of findings. Evidence shows the pack was applied and completed.

**Non-Compliant Example:** Every change request goes through the same 80-question checklist regardless of type. A minor configuration change to a non-critical system requires the same effort as a new high-impact application. Teams routinely bypass or rush through the evaluation. The checklist has not been updated in three years despite new standards and patterns. Change-type packaging is not implemented.

## 3. Applicability

This standard applies to Governance / Risk assets and changes. Compliance is required when: new evaluation packs or templates are created; change types are defined or revised; or packs are updated to reflect new standards or risk profiles.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evaluation templates/packs exist and are used

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **ITIL4-CHG** (ITIL) -- Change Enablement practice -- Maximizes successful service and product changes by managing risk, authorizing changes, and managing the change schedule; supports change governance and standards evaluation.
- **NISTCSF2-GV.OC** (NIST) -- GV.OC — Organizational Context -- Understanding the organization's mission, stakeholder expectations, and dependencies to inform risk management decisions; supports governance context and standards ownership.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-01
- SRO-04

#### 5.2.2 Related Standard

GOV-01, GOV-02, GOV-06, GOV-07, GOV-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
