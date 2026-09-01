---
standard_id: VEND-06
title: "Third-party components should be tracked for critical systems"
domain: "Vendor & External Dependency"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRD-01]
reference_ids: [NIST800-161r1, NIST800-53r5-RA-5, COBIT2019-APO10, ITIL4-SUPM, NISTCSF2-GV.SC]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "SBOM or dependency inventory exists for critical systems"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.vend-06.v1}}
## 1. Standard Statements

- Third-party component inventory must be maintained for critical systems; inventory must support vulnerability response.
- Component inventories must be updated when dependencies change or vulnerabilities are disclosed; updates must be traceable.

## 2. Purpose

### 2.1 Understanding This Standard

Vendor & External Dependency standards establish expectations for how external services are identified, owned, and governed.

Teams encounter this standard when new critical systems are deployed, dependencies are added or updated, or vulnerability disclosures require component identification.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API maintains an SBOM; when a critical vulnerability was disclosed in a logging library, the team identified affected services within 2 hours and patched within the SLA. The CRM build pipeline generates dependency inventories on each release. Evidence includes SBOM or dependency inventory for critical systems.

**Non-Compliant Example:** A billing system uses 50+ third-party libraries; no inventory exists. A supply chain vulnerability in a popular package was disclosed; the organization could not determine if it was affected. Dependency updates are not tracked. Auditors find no SBOM or dependency inventory for critical systems.

## 3. Applicability

This standard applies to Vendor & External Dependency assets and changes. Compliance is required when: new critical systems are deployed; dependencies are added or updated; or vulnerability disclosures require component identification.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

SBOM or dependency inventory exists for critical systems

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-161r1** (NIST) -- NIST SP 800-161r1 -- Supply chain risk management practices for identifying and managing third-party dependencies; supports APP-06.
- **NIST800-53r5-RA-5** (NIST) -- RA-5 Vulnerability Monitoring and Scanning -- Requires scanning/monitoring for vulnerabilities and timely remediation; supports vulnerability management standards.
- **COBIT2019-APO10** (COBIT) -- APO10 Managed Vendors -- Manages IT-related vendor relationships to minimize risk and ensure service quality; supports supplier inventory, contracts, and oversight.
- **ITIL4-SUPM** (ITIL) -- Supplier Management practice -- Ensures suppliers and their performance are managed appropriately to support seamless delivery; supports vendor inventory, contracts, SLAs, and exit planning.
- **NISTCSF2-GV.SC** (NIST) -- GV.SC — Supply Chain Risk Management -- Manages supply chain risks through establishing processes with external parties; supports vendor identification, agreements, and third-party tracking.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01

#### 5.2.2 Related Standard

APP-06, VEND-04, SEC-04, SEC-09, PLAT-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
