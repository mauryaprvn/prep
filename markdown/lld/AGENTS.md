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
- Keep the order below. Omit conditional sections that do not apply; do not invent
  concurrency, hardware, or lifecycle detail.
- A rewritten note is no longer than the note it replaces. The layer chain and the
  practice give depth; more sections do not.

## Canonical Note Order

A note teaches first and serves lookup second. Sections 1 to 6 derive the design:
a type appears in the layer whose requirement needs it. Sections 7 to 15 hold the
finished design for lookup. They summarise and name the layer; they do not explain
a decision again. Sections 16 to 18 test the reader. The reader site finds a
section by its heading text, not by its position.

```text
Derive
1. Interview Positioning: questions only
2. What Are We Designing?: the original prompt, scope, running example
3. Glossary
4. Clarifying Questions
5. Requirements and Use Cases: ends with a one-line "Try it yourself" prompt
6. Layer 1 to Layer N: one requirement each; optional layers last
Look up
7. How We Derive the Entities
8. Core Types: primitives/enums, value types, interfaces, entities
9. Entity and Communication Diagram
10. Design Patterns Used and SOLID in This Design
11. External Inputs (when applicable)
12. State Machine and Sub-Component Lifecycle (when applicable)
13. Communication Protocol and Notification Flow (when applicable)
14. Concurrency Model (when applicable)
15. Decisions, Edge Cases, Extension Points, Staff-Level Summary
Practise
16. Practice: Change One Requirement, Transfer Problem, Rebuild Check, Recall Cards
17. Principles and Where Else They Apply
18. Evidence
```

The layers replace Conceptual Foundations, Why Not the Naive Approach? and the
Chosen Algorithm sections in a new or rewritten note. Older notes keep them until
a rewrite.

## Always Apply

- Use idiomatic Go unless the user asks for another language.
- Give each layer the full chain of the playbook's Layer N block: requirement,
  first attempt, an input on which it fails, invariant, smallest change, code,
  principle.
- Ask the reader for an output in `### Your turn`, Practice and Recall Cards: a
  value, a table row, a signature or the smallest change. Put the answer in a
  plain-text `<details>`. A layer names its first attempt and asks no question.
- State each principle with the condition under which it holds. A principle
  without that condition is not finished.
- Make no claim stronger than its evidence. A counterexample shows that one
  approach fails on one input. A guarantee names its assumptions. A pattern name
  needs the structure of that pattern in the code.
- Map each claim that the lab can test to a test name in the Evidence section.
  Mark the other claims `Not checked`.
- Show real code for mechanisms that carry the main invariant or failure behavior.
- When the design has more than one component, open What Are We Designing? with
  a component figure: a hand-made SVG of the components and the messages between
  them. Show each component as one box with its role in a few words, and label
  each arrow with what it carries. Do not show locks, fields, IDs or algorithms;
  later sections show them. Example: `assets/chat-application-lld/00-components.svg`.
- Use the right diagram for the question: class for static structure, SVG state
  machine for one component's lifecycle, and sequence diagram for time-ordered
  interactions.
- Follow the [shared diagram instructions](../../instructions/diagrams/AGENTS.md).
  Number each step in a sequence so the prose can point to it. Use one arrow style
  each for a call, the value a call returns, and a push, and explain them in a
  legend. Group the server-side objects in one box, and put a short note where a
  value is computed. Example:
  `assets/chat-application-lld/03-send-and-ack.svg`.
- Keep code consistent with the stated ownership, interface, and concurrency model.
- Keep How We Derive the Entities, Core Types and the class diagram in sync. Each
  class of the diagram has a row in the derivation table and a type in Core Types,
  with the same name in all three. The prose uses that name too. The playbook's
  One set of types rule has the details.
- Sort the nouns in How We Derive the Entities with the eight tests in the
  playbook's Sorting rules. The tests give a default. When the scope of the design
  changes the answer, say so in the reason. Each kept type also answers the
  removal question: what fails without it? [LLD Best Practices](lld-best-practices.md)
  teaches the same tests. Change both together.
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
When a rule makes a sentence stiff or hard to follow, break the rule. Prose must
read like one engineer who explains the design to another.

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
