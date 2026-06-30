---
standard_id: INT-02
title: "Interfaces must declare protocol frequency and direction"
domain: "Integration & Interface"
togaf_domain: "Application Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRC-03, SRO-01]
reference_ids: [ISO42010-2022, COBIT2019-APO03, DMBOK2-DII]
required_fields: [interfaces.protocol, interfaces.frequency, interfaces.direction]
evidence_types: [None]
verification_summary: "Presence checks + allowed values"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-02.v1}}
## 1. Standard Statements

- Protocol, frequency, and direction must be recorded in the interface catalog for each interface.
- Interface metadata must be updated when integration patterns change; changes must be communicated to consumers.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRC-03 — Favor consistent approaches across the enterprise
- SRO-01 — Design for sustainable scale

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment gateway interface declares protocol REST, frequency real-time, direction bidirectional. Capacity planning uses the frequency data. A security review knows the traffic pattern. When the protocol changes to gRPC, the catalog is updated.

**Non-Compliant Example:** An integration runs a nightly batch but the catalog has no frequency. A platform change assumes low-volume traffic. The batch overwhelms the system. Troubleshooting takes hours because protocol and direction were undocumented.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks + allowed values

### Required metadata fields

- `interfaces.protocol`
- `interfaces.frequency`
- `interfaces.direction`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-APO03** (COBIT) -- APO03 Managed Enterprise Architecture -- Establishes and manages an enterprise architecture framework including principles, standards, models, and governance; basis for architecture compliance and pattern use.
- **DMBOK2-DII** (DAMA) -- Ch. 8 — Data Integration and Interoperability -- Defines practices for moving and consolidating data across systems; supports intentional data movement, interface contracts, and integration inventory.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-03
- SRO-01

#### 5.2.2 Related Standard

INT-01, INT-07, INT-08, INT-10, APP-06

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
