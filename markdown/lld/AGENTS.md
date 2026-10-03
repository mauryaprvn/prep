# LLD Note Instructions

This file routes LLD work. It complements the root `AGENTS.md` and takes
precedence in `markdown/lld/`.

## Scope

LLD explains software internals: domain models, types, interfaces, state machines,
algorithms, ownership, and concurrency. HLD explains distributed services, data
stores, queues, capacity, and availability. Put HLD work in `markdown/system-design/`.

## When To Read The Playbook

- Read [`LLD_PLAYBOOK.md`](LLD_PLAYBOOK.md) before creating a new LLD note or
  substantially rewriting an existing one.
- For a focused correction, read only the playbook section that governs the changed
  material, and its render shape. Each `###` in the playbook has the exact heading of
  one note section. Read one section with:

  ```bash
  awk -v s='### Clarifying Questions' 'index($0,s)==1{f=1;print;next} /^##/{f=0} f' markdown/lld/LLD_PLAYBOOK.md
  ```
- Keep the relative order of applicable sections. Omit conditional sections that do
  not apply; do not invent concurrency, hardware, or lifecycle detail.

## Canonical Note Order

```text
1. Interview Positioning
2. What Are We Designing?
3. Glossary
4. Clarifying Questions
5. Requirements and Use Cases
6. How We Derive the Entities
7. Core Types: primitives/enums, value types, interfaces, entities
8. Entity and Communication Diagram
9. Design Patterns Used and SOLID in This Design
10. Conceptual Foundations
11. External Inputs (when applicable)
12. State Machine and Sub-Component Lifecycle (when applicable)
13. Algorithm Motivation, Visualisation, and Code (when applicable)
14. Communication Protocol and Notification Flow (when applicable)
15. Concurrency Model (when applicable)
16. Decisions, Edge Cases, Extension Points, Staff-Level Summary
```

## Always Apply

- Use idiomatic Go unless the user asks for another language.
- Show real code for mechanisms that carry the main invariant or failure behavior.
- Use the right diagram for the question: class for static structure, SVG state
  machine for one component's lifecycle, and sequence diagram for time-ordered
  interactions.
- Keep code consistent with the stated ownership, interface, and concurrency model.
- Name design patterns the way [Design Patterns in Go](../golang/design-patterns.md)
  names them. That note is the source of truth for pattern names and recognition
  rules. The playbook's Design Patterns Used section lists the few extra names an
  LLD note may use.
- Put a note's runnable code in `labs/lld/<name>/`, and link the folder once from the
  note, for example `[labs/lld/splitwise](../../labs/lld/splitwise/)`. The reader
  pairs the note and the lab from that link and shows the lab as `<Name> (Code)`.

## Render Norms

The reader site turns LLD sections into visuals. It finds a section by its heading
and reads only fixed shapes. Each playbook section ends with its **Render shape**.

- Use the exact `##` heading text of the playbook section. A number prefix and
  letter case do not matter. Omit a section that does not apply.
- Use the exact table headers and column order. Put extra columns at the end.
- Write type names in backticks, with the exact identifier from the class diagram.
- Do not put HTML in a section with a render shape. Do not use em dashes in headings.

## Writing Style: ASD-STE100

Write LLD prose in ASD-STE100 Simplified Technical English. Target about 80%
compliance; apply the writing rules, not the full approved-word dictionary.

- Keep descriptive sentences to 25 words or fewer. Keep instructions to 20 words or
  fewer and start them with the verb.
- Use active voice and simple tenses: present, past, or future.
- Do not use `-ing` verb forms. Technical names such as "running sum" are allowed.
- Use one term for one concept. Define it once in the glossary and do not use
  synonyms later.
- Keep noun clusters to three words or fewer. Keep articles such as `the` and `a`.
- Keep paragraphs to six sentences or fewer.
- Treat type names in backticks as technical names; vocabulary rules do not apply to
  them. Apply the prose rules to diagram labels too, for example `Event [guard] / effect`.
- A flash-card answer, table cell, or rejected reason must make sense without its
  surrounding paragraph.
- Put one idea in each bullet or table cell, in two sentences or fewer.
- Do not use em dashes. Use a full stop or a comma.
