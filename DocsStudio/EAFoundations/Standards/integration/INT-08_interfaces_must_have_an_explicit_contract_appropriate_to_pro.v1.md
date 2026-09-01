---
standard_id: INT-08
title: "Interfaces must have an explicit contract appropriate to protocol"
domain: "Integration & Interface"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [DEA-02, SRC-03]
reference_ids: [ISO11179-31-2023, ISO42010-2022, COBIT2019-APO03, DMBOK2-DII]
required_fields: [interfaces.description, interfaces.protocol]
evidence_types: [Link]
verification_summary: "Contract/spec reference exists (OpenAPI/schema/file layout) where applicable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-08.v1}}
## 1. Standard Statements

- Contract (schema or format) must be documented and discoverable; format must be appropriate to the protocol.
- Contracts must be versioned and published to a catalog accessible to producing and consuming teams.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-02 — Ensure data is understandable, discoverable, and traceable
- SRC-03 — Favor consistent approaches across the enterprise

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The Order API has an OpenAPI spec published to the API catalog. Consumers generate clients from the spec. Schema changes are versioned. A breaking change triggers a new version and deprecation notice. Integration testing uses the contract for validation.

**Non-Compliant Example:** An integration relies on undocumented JSON structure. A consumer assumes a field type; the provider changes it. Production breaks. No contract exists to validate against. Debugging requires reverse-engineering the actual payload.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Contract/spec reference exists (OpenAPI/schema/file layout) where applicable

### Required metadata fields

- `interfaces.description`
- `interfaces.protocol`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO11179-31-2023** (ISO) -- ISO/IEC 11179-31:2023 -- Metadata registry concepts supporting consistent definitions and discoverability; supports DATA-06.
- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **DMBOK2-DII** (DAMA) -- Ch. 8 — Data Integration and Interoperability -- Defines practices for moving and consolidating data across systems; supports intentional data movement, interface contracts, and integration inventory.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- SRC-03

#### 5.2.2 Related Standard

DATA-06, DATA-10, INT-02, INT-07, APP-06

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
