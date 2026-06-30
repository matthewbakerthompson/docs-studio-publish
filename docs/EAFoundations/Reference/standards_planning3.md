Data Architecture & Information Standards

Data Architecture & Information Standards define enterprise expectations for how data is classified, managed, shared, protected, and used across the organization. These standards ensure data is treated as a durable enterprise asset while supporting regulatory, operational, and analytical needs.

DATA-01 — Data Ownership and Stewardship Must Be Defined

Standard statement(s)

All data assets must have clearly identified ownership and stewardship responsibilities.

Data ownership and stewardship roles must be documented and discoverable.

Derived from principles themes
Data as an Enterprise Asset · Business & Strategy Alignment

Where derived

Data governance best practices

ISO/IEC 42010 stakeholder responsibility concepts

Audit, regulatory, and accountability requirements

DATA-02 — Data Must Be Classified and Handled Appropriately

Standard statement(s)

All data must be classified according to the organization’s data classification scheme.

Data handling, storage, transmission, and access must align with its classification.

Derived from principles themes
Security & Risk by Design · Data as an Enterprise Asset

Where derived

Information security and risk management practices

Regulatory and compliance expectations

Data protection and privacy requirements

DATA-03 — Authoritative Sources of Data Must Be Identified

Standard statement(s)

Authoritative sources for key data elements must be explicitly identified.

Downstream systems must not redefine or override authoritative data without documented justification.

Derived from principles themes
Data as an Enterprise Asset · Simplicity, Reuse & Consistency

Where derived

Master and reference data management practices

Data quality and consistency requirements

Reporting and reconciliation risk considerations

DATA-04 — Data Movement Must Be Intentional and Documented

Standard statement(s)

Movement of data between systems must be intentional, documented, and justified.

Uncontrolled or ad hoc data replication must be avoided.

Derived from principles themes
Data as an Enterprise Asset · Security & Risk by Design

Where derived

Data lineage and traceability practices

Security and data leakage risk management

Regulatory reporting and audit expectations

DATA-05 — Data Duplication Must Be Minimized and Understood

Standard statement(s)

Data duplication must be minimized where practical.

Where duplication is necessary, ownership, synchronization, and reconciliation responsibilities must be clearly defined.

Derived from principles themes
Simplicity, Reuse & Consistency · Data as an Enterprise Asset

Where derived

Data quality management practices

Operational reconciliation and reporting risk

Cost and complexity reduction goals

DATA-06 — Data Structures and Definitions Must Be Understandable

Standard statement(s)

Data structures and key data elements must be defined in a way that is understandable to intended consumers.

Business meaning should be documented where ambiguity exists.

Derived from principles themes
Data as an Enterprise Asset · Business & Strategy Alignment

Where derived

Metadata management practices

Business glossary and semantic consistency concepts

Analytics and reporting reliability requirements

DATA-07 — Data Access Must Be Controlled and Appropriate

Standard statement(s)

Access to data must be granted based on role, purpose, and data classification.

Access controls must align with security and compliance expectations.

Derived from principles themes
Security & Risk by Design · Data as an Enterprise Asset

Where derived

Identity and access management practices

Least-privilege and need-to-know principles

Audit and compliance requirements

DATA-08 — Data Retention and Disposal Must Be Managed

Standard statement(s)

Data retention and disposal must align with regulatory, legal, and business requirements.

Data must not be retained longer than necessary without documented justification.

Derived from principles themes
Security & Risk by Design · Scalability, Resilience & Operability

Where derived

Records management and retention standards

Legal, regulatory, and privacy obligations

Storage cost and operational risk considerations

DATA-09 — Analytical and Operational Data Uses Must Be Delineated

Standard statement(s)

Operational and analytical data uses must be intentionally delineated where scale, performance, or risk considerations require it.

Architectures must avoid unintended operational impact from analytical workloads.

Derived from principles themes
Scalability, Resilience & Operability · Data as an Enterprise Asset

Where derived

Data warehousing and analytics architecture practices

Performance isolation and workload management concepts

Operational stability requirements

DATA-10 — Data Lineage and Traceability Must Be Supported Where Required

Standard statement(s)

For critical data, lineage and traceability must be supported to enable audit, investigation, and impact analysis.

Lineage expectations must align with data criticality and risk.

Derived from principles themes
Security & Risk by Design · Data as an Enterprise Asset

Where derived

Regulatory reporting and audit practices

Risk management and impact assessment needs

Data quality and governance maturity models



Application Architecture Standards (with derivation)
APP-01 — Application Ownership Must Be Defined

Standard statement(s)

Every application must have a clearly identified owning team or role responsible for its lifecycle, architectural decisions, and operational support.
Application ownership must be documented and discoverable.

Derived from principles themes
Business & Strategy Alignment · Scalability, Resilience & Operability

Where derived

TOGAF Application Architecture (accountability for application lifecycle)

ISO/IEC 42010 stakeholder responsibility and concern traceability

Operational risk and incident management practices requiring clear ownership

APP-02 — Applications Must Have a Defined Purpose and Scope

Standard statement(s)

Applications must have a clearly articulated business purpose and defined scope.
Applications must not duplicate existing capabilities without documented justification.

Derived from principles themes
Business & Strategy Alignment · Simplicity, Reuse & Consistency

Where derived

TOGAF Business-to-Application alignment concepts

Capability-based planning practices

Portfolio rationalization and redundancy reduction practices

APP-03 — Application Responsibilities Must Be Clearly Separated

Standard statement(s)

Application designs must separate responsibilities to avoid tightly coupled or monolithic behavior where it is not intentional.
Changes in one area of functionality should not unnecessarily impact unrelated areas.

Derived from principles themes
Simplicity, Reuse & Consistency · Scalability, Resilience & Operability

Where derived

ISO/IEC 42010 separation of concerns

Established software architecture principles (modularity, cohesion)

Operational resilience and change isolation practices

APP-04 — Configuration Must Be Externalized from Application Code

Standard statement(s)

Environment-specific configuration values must be separated from application logic.
Sensitive configuration values must be handled in accordance with security and data handling expectations.

Derived from principles themes
Security & Risk by Design · Scalability, Resilience & Operability

Where derived

Secure-by-design architecture practices

Modern deployment and environment management patterns

Risk management and credential handling expectations

APP-05 — Applications Must Be Designed to Support Change

Standard statement(s)

Applications must be designed to accommodate expected changes without requiring significant rework or redesign.
Design choices should favor approaches that reduce downstream impact when requirements evolve.

Derived from principles themes
Simplicity, Reuse & Consistency · Scalability, Resilience & Operability

Where derived

TOGAF emphasis on change-ready architecture

Long-term maintainability and technical debt management practices

Portfolio lifecycle and cost-of-change considerations

APP-06 — Application Dependencies Must Be Explicit

Standard statement(s)

Dependencies on other applications, services, or platforms must be intentionally identified and documented.
Implicit or hidden dependencies must be avoided.

Derived from principles themes
Simplicity, Reuse & Consistency · Security & Risk by Design

Where derived

ISO/IEC 42010 architectural dependency visibility

Incident management and root-cause analysis practices

Security and supply-chain risk considerations

APP-07 — Applications Must Handle Errors and Failures Predictably

Standard statement(s)

Applications must handle error conditions and failures in a controlled and predictable manner.
Failure handling must not expose sensitive information or cause cascading failures.

Derived from principles themes
Scalability, Resilience & Operability · Security & Risk by Design

Where derived

Resilience engineering and fault-tolerance practices

Secure error-handling expectations

Operational stability and incident reduction practices

APP-08 — Application Logging Must Support Operations and Risk Management

Standard statement(s)

Applications must generate sufficient logging to support monitoring, troubleshooting, audit, and incident response.
Logging must be appropriate to the sensitivity and criticality of the application.

Derived from principles themes
Scalability, Resilience & Operability · Security & Risk by Design

Where derived

Operational monitoring and observability practices

Audit and forensic investigation requirements

Security incident detection and response expectations

APP-09 — Application Lifecycle States Must Be Managed

Standard statement(s)

Applications must have clearly defined lifecycle states, including active use, maintenance, and retirement.
Lifecycle decisions must consider operational, risk, and business impacts.

Derived from principles themes
Business & Strategy Alignment · Scalability, Resilience & Operability

Where derived

Application portfolio management practices

Cost, risk, and technical debt management frameworks

Decommissioning and data retention considerations

APP-10 — Redundant Application Capabilities Must Be Evaluated

Standard statement(s)

New applications or significant enhancements must be evaluated for overlap with existing capabilities.
Where overlap exists, reuse or consolidation should be considered.

Derived from principles themes
Business & Strategy Alignment · Simplicity, Reuse & Consistency

Where derived

Capability-based planning and reuse strategies

Portfolio optimization practices

Long-term cost and complexity reduction goals