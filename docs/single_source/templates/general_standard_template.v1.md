---
standard_id: "{{standard_id}}"
title: "{{title}}"
domain: "{{domain}}"
togaf_domain: "{{togaf_domain}}"
phase: "{{phase}}"
fast_path_gate: {{fast_path_gate}}
severity: "{{severity}}"
status: "{{status}}"
version: "{{version}}"
owner: "{{owner}}"
change_type: "{{change_type}}"
supersedes_version: "{{supersedes_version}}"
approval_status: "{{approval_status}}"
approval_date: "{{approval_date}}"
approved_by: "{{approved_by}}"
approval_reference: "{{approval_reference}}"
approval_evidence_link: "{{approval_evidence_link}}"
derived_principles: {{derived_principles}}
reference_ids: {{reference_ids}}
required_fields: {{required_fields}}
evidence_types: {{evidence_types}}
verification_summary: "{{verification_summary}}"
supported_by_patterns: "{{supported_by_patterns}}"
---

# {{standard_id}} — {{title}}

## 1. Standard Statements

- {{substatement_1_control}}
- {{substatement_2_control}}

{{chunk:cross.governance.classification_notice.internal.v1}}

{{chunk:cross.governance.version_control_record.v1}}

{{chunk:cross.governance.approval_record.v1}}

## 2. Purpose

### 2.1 Understanding This Standard

{{domain}} standards establish {{domain_overarching_description}}.

Teams encounter this standard when {{encounter_conditions}}.

This standard exists to operationalize the following architectural principles:

- {{principle_1_id}} — {{principle_1_statement}}
- {{principle_2_id}} — {{principle_2_statement}}

Teams can accelerate compliance by adopting approved patterns:

- {{pattern_1_name_or_id}} — {{pattern_1_alignment}}
- {{pattern_2_name_or_id}} — {{pattern_2_alignment}}

### 2.2 Practical Examples

**Compliant Example:** *Describe a concrete scenario where a team or system meets this standard. Be specific enough that a reader can compare their own situation.*

**Non-Compliant Example:** *Describe a concrete scenario where this standard is not met. Explain the real-world consequences — operational risk, audit exposure, team friction, etc.*

## 3. Applicability

> *Describe when and where this standard applies (e.g., all new applications, data assets with PII, externally-facing interfaces).*

### 3.1 Exceptions and Considerations

> *Describe the exception/waiver process for this standard. Include what must be submitted, who approves, and what remediation expectations apply. For fast-path gates, note that exceptions require ARB approval.*

## 4. Verification & Evidence

{{verification_summary}}

{{chunk:cross.governance.verification_evidence_block.v1}}

### Required metadata fields

{{foreach:required_fields}}
- `{{_item}}`
{{/foreach}}

## 5. References

### 5.1 Governance Framework References

> *Populate a table or list with reference_id, source organization, and a brief description of how the reference supports this standard. Refer to `governance_references.v1.csv` for full citation details.*

### 5.2 Internal References

#### 5.2.1 Derived from Principles

> *List the principles this standard traces to, with their domain and statement. Refer to `standards_principles.md` for full principle definitions.*

#### 5.2.2 Related Standard

> *List up to 5 meaningful related standard IDs. Prefer the strongest conceptual, dependency, control, or lifecycle relationships, and include cross-domain links when they are more relevant than neighboring standards.*

#### 5.2.3 Satisfied by Patterns

> *List any approved patterns that help teams comply with this standard. Link to pattern documents where available. If none: "No approved pattern linked yet."*

---

{{chunk:cross.traceability.principles_standards_patterns.v1}}

{{chunk:cross.governance.references_framework_block.v1}}

{{chunk:cross.governance.glossary_reference.v1}}

{{chunk:cross.governance.change_history.v1}}

{{chunk:cross.governance.document_footer.v1}}
