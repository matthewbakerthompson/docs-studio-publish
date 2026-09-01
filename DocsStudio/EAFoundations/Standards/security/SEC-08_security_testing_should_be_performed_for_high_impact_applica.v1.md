---
standard_id: SEC-08
title: "Security testing should be performed for high-impact application changes"
domain: "Security & Risk Architecture"
togaf_domain: "Application Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, SRD-03]
reference_ids: [NIST800-53r5-SA-11, OWASP-ASVS4-V7, COBIT2019-BAI03, NISTCSF2-ID.RA]
required_fields: []
evidence_types: [Link]
verification_summary: "Security test evidence exists for high-impact changes"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-08.v1}}
## 1. Standard Statements

- Security testing appropriate to risk must be performed for high-impact application changes; scope must be documented.
- Testing findings must be tracked and remediated before production release; remediation must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new high-impact applications are deployed, significant application changes are released, or new interfaces handling sensitive data are added.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A new payment API underwent SAST, DAST, and a focused penetration test before release. 4 high-severity findings were identified; all were remediated and verified before production deployment. Evidence includes test reports and remediation tracking. A similar approach was used for a major CRM upgrade handling PII.

**Non-Compliant Example:** A new customer data export feature was released without security testing. A SQL injection vulnerability was discovered in production and exploited. No security test evidence exists for the release. Findings from an external assessment were not fully remediated before go-live. Auditors find no evidence of security testing for high-impact changes.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new high-impact applications are deployed; significant application changes are released; or new interfaces handling sensitive data are added.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Security test evidence exists for high-impact changes

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SA-11** (NIST) -- SA-11 Developer Testing and Evaluation -- Requires testing/evaluation for security/privacy during development; supports security testing expectations.
- **OWASP-ASVS4-V7** (OWASP) -- V7 (Error Handling and Logging) -- Implementation guidance for application error handling and logging; supports APP-07 and APP-08.
- **COBIT2019-BAI03** (COBIT) -- BAI03 Managed Solutions Identification and Build -- Manages solution design, development, and testing aligned with requirements and architecture; supports separation of concerns, error handling, and security testing.
- **NISTCSF2-ID.RA** (NIST) -- ID.RA — Risk Assessment -- Understands cybersecurity risk to the organization, assets, and individuals; supports threat modeling, vulnerability management, and remediation SLAs.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- SRD-03

#### 5.2.2 Related Standard

SEC-04, SEC-05, SEC-09, APP-07, INT-13

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
