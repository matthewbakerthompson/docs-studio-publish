> **Inherited and superseded.** This document describes the operating model
> of the organization CardWorks inherited its starter architecture corpus
> from. It is not CardWorks guidance and nothing in it is in force. It is
> retained unedited for provenance. The "Fast path" terminology it uses is
> retired at CardWorks; see [the folder note](README.md), and
> `docs/EAFoundations/Standards/` for what CardWorks actually requires.

# Fast Path Architecture: Standards as Code in a Living Enterprise Model
*Subtitle: Turning governance from documents into executable policy*

Two months have now passed since I wrote about the idea of Metamodel Driven Quantitative Architecture. In that time I’ve designed a comprehensive metamodel, built several supporting software components, and shipped my first Python package.

Now comes the harder part: explaining *why* this work matters to the rest of the organization. The question I kept hearing was simple and persistent: **how do you turn principles and standards into something the system can actually enforce?**

That question exposes the core promise of MDQA. If architecture is meant to be *living*—running alongside the enterprise—then governance cannot live in PDFs. It has to live **inside the model**, where it can be evaluated continuously.

This post connects the dots: why **standards‑as‑code** is the missing layer that makes MDQA operational, and how it enables a **fast path** for teams that comply. It also explains how **Principles → Standards → Patterns → Guidance** fit together inside a living enterprise model so governance becomes measurable, automatable, and fast.

---

## The missing layer in most architecture programs

Most EA programs have principles. Many have standards. Some even have patterns. But few have **a system that verifies compliance** without human inspection.

That gap is why:
- Architecture review becomes a bottleneck  
- Standards are selectively followed  
- Teams treat governance as a tax instead of an accelerator

The answer isn’t more documentation. It’s **standards as code**—structured, testable rules that are evaluated automatically.

---

## The MDQA foundation: a living enterprise model

MDQA (Metamodel-Driven Quantitative Architecture) flips the usual approach. Instead of making diagrams the source of truth, we make the **metamodel** the source of truth.

That means:
- entity types and relationships are defined once  
- metadata is captured consistently  
- diagrams and dashboards are generated from that model  

In this setup, **standards become data**—and can be enforced the same way any other business rule is enforced.

---

## Principles, standards, patterns, guidance — the system

Here’s the structure we use:

- **Principles** define *why* we make decisions (intent).  
- **Standards** define *what must be true* (testable requirements).  
- **Patterns** define *how to comply repeatedly* (approved solutions).  
- **Guidance** provides optional advice when standards don’t apply.  

This gives teams clarity **and** lets the system automate compliance.

---

## The fast path model

We operate one intake with **two paths**:

**Path A — Permitting Path**  
Used when standards fail, risk is high, or deviation is required.

**Path B — Fast Path**  
If standards are satisfied and metadata is complete, the request proceeds without ARB.

The key is that the **system decides**, not a meeting. Standards are the gating logic.

---

## What “standards as code” actually means

A standard is not just a sentence. It is a **structured record** with:

- applicability rules  
- required fields  
- verification logic  
- evidence requirements  
- waiver policy  

That structure enables automated checks.

**Example: “All apps must have an App ID”**
- required field: `systems.system_id`
- validation: reject if missing  
- evidence: link to system of record  

