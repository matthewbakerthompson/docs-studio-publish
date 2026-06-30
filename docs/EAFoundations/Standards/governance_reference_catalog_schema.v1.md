# Regulatory / Governance Reference Catalog (Schema v1)

This catalog is the **source of truth** for external governance references that we cite from standards (TOGAF, NIST, ISO, Basel/BCBS, OWASP, etc.).

It supports:
- Consistent “Where derived” citations (no duplicated links across standards)
- Traceability and defensibility (standard → reference → control/principle/section)
- Future automation (e.g., “show all standards derived from NIST 800-53 AU controls”)

---

## 1) Reference record (`governance_references.v1.csv`)

Each row is one citable reference (document + optional section/control).

### Required fields
- `reference_id`  
  Stable ID we control. Convention: `<FRAMEWORK>-<DOC>-<SECTION>`, e.g.:
  - `TOGAF9.1-CH23` (Architecture Principles)
  - `TOGAF9.1-CH48` (Architecture Compliance)
  - `NIST800-53r5-AU-2`
  - `ISO27002-2022-5.12`
  - `BCBS239-P1`
  - `OWASP-ASVS4-V7`

- `framework`  
  Examples: TOGAF, NIST, ISO, BCBS, OWASP.

- `document_title`
- `version`  
  Examples: `9.1`, `10`, `Rev. 5`, `2022`, `v4.0`.

- `publisher`  
  Examples: The Open Group, NIST, ISO/IEC, BIS (Basel Committee), OWASP.

- `canonical_url`  
  Prefer the official publisher landing page; can also store PDF URL.

- `section_or_control`  
  Human-readable pointer: chapter/section/control/principle.

- `summary`  
  1–3 sentences: what this reference says that matters to us.

### Optional fields
- `parent_reference_id`  
  Used to model **reference families** (document → control/principle). Example:
  - `NIST800-53r5` (parent document)
  - `NIST800-53r5-AU-2` (child control; parent is `NIST800-53r5`)

- `pdf_url`
- `topic_tags` (semicolon-separated)  
  Examples: `logging;monitoring`, `data-classification`, `access-control`, `architecture-governance`

- `notes`

---

## 2) Standard linkage (`standard_reference_links.v1.csv`)

Many-to-many table that links standards to references.

### Required fields
- `standard_id` (e.g., `DATA-02`)
- `reference_id` (must exist in `governance_references.v1.csv`)
- `relationship_type` (enum)
  - `derived_from` (primary justification)
  - `supports` (reinforces but not primary)
  - `implementation_guidance` (how-to guidance)

### Optional fields
- `mapping_notes`  
  Short explanation of how the reference supports the standard.

---

## 3) How this will be used

- Standards will cite **reference IDs** in “Where derived”, plus optionally include 1–2 key URLs.
- The catalog provides the canonical URLs, versions, and summaries.

