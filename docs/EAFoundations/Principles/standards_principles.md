# Standards Principles (Principle Domains)

These principles are organized into **five principle domains**. Each standard should cite one or more principles in `derived_from_principles`.

---

## Principle Domain 1 — Business & Strategy Alignment

**Domain overview**  
Architecture exists to enable the business. Technology decisions should be tied to business objectives, customer impact, regulatory context, and long-term direction.

**Core principles**
- **BSA-01 — Architecture decisions should support business outcomes**  
  Decisions must trace to a clear business purpose and outcome.
- **BSA-02 — Prefer enterprise value over local optimization**  
  Favor enterprise-wide impact over team-specific gains.
- **BSA-03 — Make trade-offs explicit**  
  Trade-offs between speed, cost, risk, and flexibility must be intentional.
- **BSA-04 — Align architecture to how the organization operates**  
  System boundaries should reflect ownership and operating realities.

---

## Principle Domain 2 — Simplicity, Reuse & Consistency

**Domain overview**  
Unnecessary complexity increases long-term risk and cost. Favor simple, reusable, and consistent designs.

**Core principles**
- **SRC-01 — Prefer simplicity over unnecessary complexity**  
  Use the simplest solution that meets requirements.
- **SRC-02 — Reuse before building new capabilities**  
  Extend or adapt existing capabilities when feasible.
- **SRC-03 — Favor consistent approaches across the enterprise**  
  Align to shared patterns to reduce fragmentation.
- **SRC-04 — Avoid creating isolated or one-off solutions**  
  One-off solutions should be explicitly justified.

---

## Principle Domain 3 — Security & Risk by Design

**Domain overview**  
Security, privacy, and risk are core design concerns, not afterthoughts.

**Core principles**
- **SRD-01 — Address security and risk early**  
  Identify risks during initial design, not after build.
- **SRD-02 — Design with least privilege and clear access boundaries**  
  Limit access intentionally and minimize exposure.
- **SRD-03 — Make risk explicit and understandable**  
  Risks and trade-offs should be visible and deliberate.
- **SRD-04 — Prefer built-in and proven security capabilities**  
  Use established, platform-native security controls.

---

## Principle Domain 4 — Data as an Enterprise Asset

**Domain overview**  
Data is a shared, governed enterprise resource that must be trusted, reusable, and managed over time.

**Core principles**
- **DEA-01 — Treat data as a shared enterprise asset**  
  Data should be usable across systems and teams.
- **DEA-02 — Ensure data is understandable, discoverable, and traceable**  
  Definitions, lineage, and ownership enable trust.
- **DEA-03 — Align data design with sensitivity and risk**  
  Data handling must match classification and risk.
- **DEA-04 — Design for responsible data use over time**  
  Account for lifecycle, retention, and stewardship.

---

## Principle Domain 5 — Scalability, Resilience & Operability

**Domain overview**  
Solutions must scale, recover, and be operable within the organization's capabilities.

**Core principles**
- **SRO-01 — Design for sustainable scale**  
  Anticipate growth in usage and integration complexity.
- **SRO-02 — Expect failure and design for recovery**  
  Assume components will fail and build for recovery.
- **SRO-03 — Make operability a first-class concern**  
  Monitoring, support, and incident response are required.
- **SRO-04 — Prefer automation over manual intervention**  
  Automate routine operations wherever feasible.
