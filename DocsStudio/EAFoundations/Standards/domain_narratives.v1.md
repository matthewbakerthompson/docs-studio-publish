# Domain Narratives (EA Standards)

This page provides a narrative view of the standards domains: what each domain protects, how standards work together, and how teams should use domains together during architecture and governance reviews.

---

## How To Use This Page

- Start with the domain that best matches your change.
- Add adjacent domains where risk crosses boundaries (security, data, vendor, operability).
- Use standards IDs to anchor decisions, then map to approved patterns for implementation.

---

## End-To-End Story

The standards system is intentionally layered:

1. **Governance (`GOV-*`)** sets intake, decision, evidence, and waiver discipline.
2. **Application (`APP-*`), Data (`DATA-*`), Integration (`INT-*`)** define design intent and structural quality.
3. **Security (`SEC-*`), Platform (`PLAT-*`), ORL (`OPS-*`)** define protection, runtime foundations, and production reliability.
4. **Vendor (`VEND-*`)** governs external dependency risk.
5. **Patterns (`PAT-*`)** provide reusable implementation paths that accelerate compliance.

---

## Domain Narratives

### Application Architecture (`APP-*`)

**Intent**: Ensure applications are purposeful, maintainable, and change-ready across lifecycle.  
**How standards work together**: ownership/scope -> design quality -> implementation discipline -> lifecycle/value optimization.  
**Common handoffs**: Integration, ORL, Security.

### Data Architecture & Information (`DATA-*`)

**Intent**: Protect data meaning, ownership, handling, and traceability over time.  
**How standards work together**: accountability -> classification/access/retention -> lineage/movement -> quality and sustainability.  
**Common handoffs**: Integration, Security, Vendor.

### Integration & Interface (`INT-*`)

**Intent**: Keep connectivity explicit, secure, observable, and evolvable.  
**How standards work together**: inventory/metadata -> trust-boundary and protection controls -> runtime observability -> lifecycle/version governance.  
**Common handoffs**: Application, Security, Vendor.

### ORL — Operability, Reliability & Lifecycle (`OPS-*`)

**Intent**: Ensure critical services can be operated, recovered, and improved safely in production.  
**How standards work together**: ownership/tiering -> monitoring/IR/recovery -> change reliability -> continuous assurance and learning.  
**Common handoffs**: Application, Platform, Governance.

### Platform, Infrastructure & Hosting (`PLAT-*`)

**Intent**: Provide secure and predictable runtime foundations for enterprise services.  
**How standards work together**: hosting/dependency clarity -> baseline technical controls -> optimization and continuous hardening.  
**Common handoffs**: Security, ORL, Application.

### Security & Risk Architecture (`SEC-*`)

**Intent**: Embed identity, protection, and risk controls from design through operation.  
**How standards work together**: identity/secrets baseline -> proactive assurance/testing/remediation -> data and logging controls.  
**Common handoffs**: Integration, Vendor, Governance.

### Vendor & External Dependency (`VEND-*`)

**Intent**: Control third-party dependency risk across onboarding, operation, and exit.  
**How standards work together**: ownership/contracting -> oversight and resilience -> lifecycle accountability and exit readiness.  
**Common handoffs**: Integration, Security, Data.

### Governance / Risk (`GOV-*`)

**Intent**: Make standards enforceable, auditable, and practical in real delivery flow.  
**How standards work together**: intake and routing -> evidence and waiver management -> program measurement and maintenance.  
**Common handoffs**: all domains.

---

## Related References

- `DocsStudio/EAFoundations/Standards/README.md`
- `docs/EAFoundations/Standards/domain_narratives.v1.md`
- `docs/EAFoundations/Standards/standards_catalog.enterprise.v1.md`
