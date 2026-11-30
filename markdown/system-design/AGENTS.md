# System Design Note Instructions

This file governs notes under `markdown/system-design/`. Use it for all subfolders. The root `AGENTS.md` also applies, and this file takes precedence on note structure, prose, and review.

## Audience and scope

Write for an experienced engineer learning the topic for the first time and revisiting it during interview preparation. Assume programming experience. Explain the storage layouts, protocols, and other domain concepts the example depends on, even when the terms are familiar.

Teach a correct mechanism in a sequence the reader can follow. Cover trade-offs, limits, configuration, and failures when they affect the example or a design decision. Link related mechanisms and dependency internals when a separate note can explain them more clearly.

## Note structure

- Use the topic name as the H1, such as `LSM Trees`. Number the main `##` sections and title them by the operation, decision, or problem they explain.
- Open with a concrete problem, an operation, or the prerequisite the reader needs to follow it. In LSM Trees, the opening explains records, pages, and files before calculating the cost of a page write. Start teaching in the first paragraph.
- Give each main section one stage of understanding. Start from the simplest useful case and add each mechanism when the example needs it. Use `###` headings for distinct steps or questions. Unnumbered subheadings work for most sections. A sequence such as `1.1` and `1.2` helps when the reader needs to distinguish or refer to adjacent stages.
- Foundation notes in `00-` to `09-` teach the main walkthrough first. Add supporting sections where they help review, such as Incidents, Design limits, Interview use, Quick reference, Check yourself, and Related notes. Choose the sections that serve the topic.
- If you include incidents, start with the observed symptom and show what to check and why. Use a single-block `<details>` for an answer the reader can try to work out. Put self-check questions after the concepts they test, preferably after the walkthrough if they would interrupt it.
- Design-problem notes in `10-problems/` follow the ADR's 13 writing beats and the staff-level rubric. Apply the same teaching and prose guidance within that structure.

## Building the explanation

- Carry one concrete example as far as it helps. Reuse its keys, file names, rates, and state so the reader can follow what changes. If a new example starts from a different state, say what that state is.
- Name the objects and where they live before describing what happens to them. Distinguish the key an application sends, the in-memory entry, the record on disk, and similarly named objects at different layers when the difference matters.
- Show an operation's input, what it does to that input, and the output it creates. A flush walks the bottom level of a sealed memtable's skip list and writes an SSTable. Compaction reads already sorted SSTables and writes replacement files. Give enough of the steps for the reader to trace one record through them.
- Show a second run against existing state when the first run from empty state leaves a rule implicit. For example, the first L0 compaction can write into an empty L1. The next one includes the L1 files whose ranges overlap the incoming batch. Show what is present before the operation, what joins it, and what is present afterward.
- Define unfamiliar terms and explain why a step is needed where the reader first encounters them. Name the actor and its action. If a reader has to ask where the bytes go or why a choice was made, fill that gap next to the operation or figure.
- Let each paragraph follow from a question or state established by the one before it. Use a short transition when the connection needs it, such as the remaining problem or a new requirement. Keep enough prose to explain the cause and effect.
- Keep related facts in the same paragraph or subsection. Move an optional comparison to a short GitHub `[!NOTE]` if the reader can skip it and still follow the example. Use `<details>` for self-check answers or optional material. Teach core steps in the visible prose.
- Use calculations when they explain a cost or decision. State what is being measured, where the work happens, and the assumptions and units before the result. Use a `text` block if it makes the arithmetic easier to read.
- Explain a trade-off through the mechanism that creates it. When the choice depends on the workload, name the conditions that make each option fit.

## Prose and figures

- Write like an engineer teaching a colleague. Use direct sentences, familiar terms, and contractions where they fit. Address the reader as “you” when describing their actions or decisions. Name the component when describing what the system does.
- Keep paragraphs short enough to follow, with room for a causal explanation. Use bold for first definitions and useful labels. Cut filler, slogans, formulaic contrasts, stock transitions, and repeated conclusions. Use simple punctuation and avoid em dashes.
- Use prose for the causal steps. Use a table, timeline, or short text diagram when it makes a layout, before-and-after state, or sequence easier to inspect. Put review tables after the explanation they summarize.
- Add a figure where it helps the reader follow data or state. Show the values that make the mechanism work, such as the full key, offset, and size in an SSTable lookup. Label the arrows with what they transfer or point to. Use before-and-after views when the state change is the point of the figure.
- Reuse a figure's layout and labels when it follows the same example. Use color consistently to highlight new parts, an active path, or an outcome. Use text labels so the figure works without relying on color. Keep text readable at the note's display size.
- Follow the root guidance for local assets and Markdown rendering. Render and inspect any SVG you change. Build an HTML preview or PDF when the requested deliverable calls for it.

## Review before finishing

- Verify facts, defaults, and limits against primary documentation or source code. Name the version when it changes the answer. Recompute estimates and check their assumptions and units. Check self-review answers and make sure prose and figures use the same keys, values, and steps.
- Reread the affected section and its neighbors in order. After each paragraph, check what happened, why it happened, and what state the next paragraph starts from. Fix missing definitions, skipped transitions, duplicate explanations, and references that no longer match the example.
- Keep the prose review scoped to the note being edited. Read it as a first-time learner and remove phrasing that interrupts the explanation. Apply a repository-wide style audit when that is part of the requested work.

## Curriculum

Use `12-curriculum/01-adr.md` as the source of truth for the learning DAG and curriculum decisions.

- Keep notes in the numbered group folders listed in the ADR file layout: `00-estimation/` to `09-specialized-structures/` for foundations, `10-problems/` for design problems (B-nodes), `11-drills/`, `12-curriculum/`, `13-redis/` for the Redis series, and `14-kafka/` for the Kafka series.
- Put a new foundation in the group for the part of a system it covers, not by F-node number. Give it the next two-digit prefix in that folder, or a lower one when other notes there depend on it.
- Keep note-scoped assets in the note's folder, for example `04-storage/assets/<note-name>/`.
- When you add, move, or rename a note, update the table in `index.md`.
- Do not create a `calibration/` folder. Link external posts, papers, and talks inline from the note they support.
- Learn foundations to interview-ready depth first, then study problems by dominant invariant.
- Create topic notes one node at a time; do not create empty notes for every DAG node upfront.
- Use `12-curriculum/02-rubric.md` for exit criteria, drill standards, and staff signals. Every design-problem note includes the S1 to S5 staff signals from the rubric.
- Treat drills as gates. If a drill fails, update the prerequisite foundation or problem notes before moving on.
