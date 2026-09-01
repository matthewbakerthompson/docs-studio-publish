> **Inherited and superseded.** This document describes the operating model
> of the organization CardWorks inherited its starter architecture corpus
> from. It is not CardWorks guidance and nothing in it is in force. It is
> retained unedited for provenance. The "Fast path" terminology it uses is
> retired at CardWorks; see [the folder note](README.md), and
> `docs/EAFoundations/Standards/` for what CardWorks actually requires.

# Standards Schema (Executable Standards)

This schema defines the minimum structure for standards so they can be **validated, enforced, and audited**. It is designed to support both the **fast path (standards-assured)** and the **permitting path (ARB)** workflows.

---

## 1) Standard record (core fields)

Each standard is a single, versioned record with these core fields:

- `standard_id` (string)  
  Unique ID, e.g., `APP-01`, `INT-06`.

- `title` (string)  
  Short, human-friendly name.

- `domain` (enum)  
  One of: Application Architecture, Data Architecture & Information, Integration & Interface, Operability, Reliability & Lifecycle, Platform, Infrastructure & Hosting, Security & Risk Architecture, Vendor & External Dependency.

- `togaf_domain` (enum)  
  One of: Business Architecture, Application Architecture, Data Architecture, Technology Architecture.

- `statement` (string)  
  The primary requirement statement (must be testable).

- `additional_statements` (array of strings, optional)  
  Secondary requirements that clarify scope.

- `derived_from_principles` (array of strings)  
  Traceability to principles (e.g., "Security & Risk by Design").

- `rationale` (string, optional)  
  Why this standard exists (risk, compliance, operability).

- `effective_date` (date)  
  When the standard is active.

- `status` (enum)  
  Draft, Active, Deprecated.

- `version` (string)  
  Version label (e.g., `v1.0`).

- `owner_group` (string)  
  Business owner (EA, DG, InfoSec).

- `phase` (enum)  
  One of: Phase 1, Phase 2. (Phase 1 standards are the initial “fast path” baseline.)

- `fast_path_gate` (boolean)  
  If true, failing this standard forces the permitting path (or requires an explicit waiver).

- `default_severity` (enum)  
  One of: INFO, LOW, MEDIUM, HIGH. Used for routing/prioritization.

---

## 2) Applicability rules

Standards must define **when they apply** so enforcement is objective.

- `applicability_rules` (array of rule objects)
  - `rule_id` (string)
  - `description` (string)
  - `applies_when` (string or expression)
  - `severity` (enum: Blocking, NonBlocking)

Example `applies_when`:
- `request.change_type in ["new","major"]`
- `data_assets.pii_flag = true`
- `interfaces.integration_type = "external"`

---

## 3) Required metadata (capture)

Standards must define **which fields must exist** for compliance.

- `required_fields` (array of field references)
  - `field_name` (string, e.g., `systems.system_id`)
  - `requirement_level` (enum: Required, Recommended)
  - `validation_rule` (string, optional)

Example:
- `systems.system_id` (Required)
- `interfaces.protocol` (Required)

---

## 4) Evidence requirements

Evidence supports auditability and waiver handling.

- `evidence_requirements` (array)
  - `evidence_type` (enum: Link, File, ReferenceId, Attestation)
  - `description` (string)
  - `required` (boolean)

Examples:
- Monitoring dashboard URL
- Contract repository link
- Security assessment ID

---

## 5) Verification rules (executable)

Each standard should define at least one **machine-verifiable rule**.

- `verification_rules` (array)
  - `rule_id` (string)
  - `rule_type` (enum: Presence, ValueConstraint, CrossEntity, PatternMatch, Custom)
  - `expression` (string)
  - `result_on_fail` (enum: FAIL, WARN)

Example:
- `expression`: `criticality = "High" -> observability_level = "Full"`
- `expression`: `pii_flag = true -> classification != "Public"`

---

## 6) Waiver policy

When a standard cannot be met, a waiver can be requested.

- `waiver_policy` (object)
  - `allowed` (boolean)
  - `required_approver_role` (string)
  - `expiry_days` (integer)
  - `required_justification` (boolean)

---

## 7) Standard pattern registry (fast path enabler)

Approved patterns and platforms allow fast-path qualification.

- `approved_patterns` (array)
  - `pattern_id` (string)
  - `pattern_name` (string)
  - `conditions` (string, optional)

- `approved_platforms` (array, optional)
  - `platform_id` (string)
  - `platform_name` (string)

---

## 8) Result model (per request)

Each request should store standard evaluation results.

- `standard_results` (array)
  - `standard_id` (string)
  - `status` (enum: PASS, FAIL, WARN, WAIVED)
  - `evidence_links` (array of strings)
  - `timestamp` (date-time)
  - `notes` (string, optional)

---

## 9) Minimal example (YAML)

```yaml
standard_id: APP-01
title: Applications Must Have an App ID
domain: Application Architecture
togaf_domain: Application Architecture
statement: All applications must have a valid App ID and owner.
derived_from_principles:
  - Accountability & Ownership
  - Security & Risk by Design
status: Active
version: v1.0
owner_group: EA

applicability_rules:
  - rule_id: APP-01-A
    description: Applies to all new or changed apps
    applies_when: request.change_type in ["new","major"]
    severity: Blocking

required_fields:
  - field_name: systems.system_id
    requirement_level: Required
  - field_name: systems.owner_org_id
    requirement_level: Required

verification_rules:
  - rule_id: APP-01-V1
    rule_type: Presence
    expression: systems.system_id != null AND systems.owner_org_id != null
    result_on_fail: FAIL

waiver_policy:
  allowed: true
  required_approver_role: ARB Chair
  expiry_days: 180
  required_justification: true
```
