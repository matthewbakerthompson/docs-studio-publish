> **Inherited and superseded.** This document describes the operating model
> of the organization CardWorks inherited its starter architecture corpus
> from. It is not CardWorks guidance and nothing in it is in force. It is
> retained unedited for provenance. The "Fast path" terminology it uses is
> retired at CardWorks; see [the folder note](README.md), and
> `docs/EAFoundations/Standards/` for what CardWorks actually requires.

# Standards Library Data Model

This data model defines the **standards library** required to store executable standards, evidence requirements, waivers, and results. It is designed to power the **fast path** (standards-assured) and **permitting path** (ARB).

---

## 1) Core entities (tables)

### `standards`
Holds the standard definition and primary metadata.

**Fields**
- `standard_id` (pk, string) — e.g., `APP-01`, `INT-06`
- `title` (string)
- `domain` (enum) — Application Architecture, Data Architecture & Information, Integration & Interface, Operability, Reliability & Lifecycle, Platform, Infrastructure & Hosting, Security & Risk Architecture, Vendor & External Dependency
- `togaf_domain` (enum) — Business, Application, Data, Technology
- `statement` (string)
- `rationale` (string, nullable)
- `status` (enum) — Draft, Active, Deprecated
- `version` (string)
- `effective_date` (date)
- `owner_group` (string)
- `created_at` (datetime)
- `updated_at` (datetime)

---

### `standard_statements`
Optional additional statements for a standard.

**Fields**
- `standard_statement_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `statement` (string)

---

### `standard_principle_links`
Traceability from standards to principle domains and core principles.

**Fields**
- `standard_principle_link_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `principle_domain` (string) — matches `standards_principles.md`
- `principle_name` (string)

---

### `standard_applicability_rules`
Rules that determine when a standard applies.

**Fields**
- `rule_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `description` (string)
- `applies_when` (string) — expression
- `severity` (enum) — Blocking, NonBlocking
- `priority` (integer, optional)

---

### `standard_required_fields`
Required metadata fields for compliance.

**Fields**
- `required_field_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `field_name` (string) — e.g., `systems.system_id`
- `requirement_level` (enum) — Required, Recommended
- `validation_rule` (string, nullable)

---

### `standard_evidence_requirements`
Evidence artifacts required for auditability.

**Fields**
- `evidence_requirement_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `evidence_type` (enum) — Link, File, ReferenceId, Attestation
- `description` (string)
- `required` (boolean)

---

### `standard_verification_rules`
Executable checks (automated rules).

**Fields**
- `verification_rule_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `rule_type` (enum) — Presence, ValueConstraint, CrossEntity, PatternMatch, Custom
- `expression` (string)
- `result_on_fail` (enum) — FAIL, WARN

---

### `standard_waiver_policy`
Waiver rules for a standard.

**Fields**
- `standard_id` (pk, fk → `standards.standard_id`)
- `allowed` (boolean)
- `required_approver_role` (string, nullable)
- `expiry_days` (integer, nullable)
- `required_justification` (boolean)

---

### `standard_patterns`
Approved patterns linked to standards (fast path qualifiers).

**Fields**
- `pattern_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `pattern_name` (string)
- `conditions` (string, nullable)

---

### `standard_platforms`
Approved platforms linked to standards (fast path qualifiers).

**Fields**
- `platform_id` (pk, string)
- `standard_id` (fk → `standards.standard_id`)
- `platform_name` (string)

---

## 2) Request evaluation (results)

### `standard_evaluations`
Stores standards evaluation per request.

**Fields**
- `evaluation_id` (pk, string)
- `request_id` (string)
- `standard_id` (fk → `standards.standard_id`)
- `status` (enum) — PASS, FAIL, WARN, WAIVED
- `timestamp` (datetime)
- `notes` (string, nullable)

---

### `standard_evaluation_evidence`
Evidence supplied for a specific evaluation.

**Fields**
- `evaluation_evidence_id` (pk, string)
- `evaluation_id` (fk → `standard_evaluations.evaluation_id`)
- `evidence_type` (enum) — Link, File, ReferenceId, Attestation
- `evidence_value` (string)

---

### `standard_waivers`
Waiver requests for failed standards.

**Fields**
- `waiver_id` (pk, string)
- `evaluation_id` (fk → `standard_evaluations.evaluation_id`)
- `requested_by` (string)
- `approved_by` (string, nullable)
- `status` (enum) — Requested, Approved, Denied, Expired
- `expires_at` (datetime, nullable)
- `justification` (string)

---

## 3) Relationships (summary)

- `standards` 1—M `standard_statements`  
- `standards` 1—M `standard_principle_links`  
- `standards` 1—M `standard_applicability_rules`  
- `standards` 1—M `standard_required_fields`  
- `standards` 1—M `standard_evidence_requirements`  
- `standards` 1—M `standard_verification_rules`  
- `standards` 1—1 `standard_waiver_policy`  
- `standards` 1—M `standard_patterns`  
- `standards` 1—M `standard_platforms`  
- `standards` 1—M `standard_evaluations`  
- `standard_evaluations` 1—M `standard_evaluation_evidence`  
- `standard_evaluations` 1—0..1 `standard_waivers`  

---

## 4) Notes and implementation guidance

- `request_id` should link to your intake/workflow system (permit or fast path).  
- Keep `expression` as a **string rule DSL** (or JSON rule) so it can be interpreted by the executable standards engine.  
- `standard_principle_links` should align to `docs/standards/standards_principles.md`.  
- If desired, add `is_fast_path_eligible` to `standards` to simplify routing.
