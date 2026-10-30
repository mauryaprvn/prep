# System Design Note Instructions

These rules apply to every note under `markdown/system-design/`, in every subfolder. Do not add an `AGENTS.md` to a subfolder; change this file instead. The root `AGENTS.md` still applies, and this file wins where the two differ.

## What a Note Is

A note is a tutorial that a student writes as study material. The student is a software engineer with about ten years of experience who is preparing for staff-level roles. A reader learns the topic from the note on first read and comes back to it at any time.

A note has three goals, in this order. When two of them conflict, the earlier one wins.

1. Correct: every fact, number, default, figure, and answer is right.
2. Complete: the note covers everything in Coverage below.
3. Simple to read: the note follows the shape, order, and figure rules below.

## Correctness

- Check every number, default, and limit against the official documentation or the source code of the system it describes. When a default changed between versions, name the version ("the default since RocksDB 8.4").
- Work out every piece of napkin math, and check its units.
- Never use a mechanism before the section that adds it. A section counts only what exists so far: a section about filters counts a pile of files, because levels arrive in a later section.
- Keep a figure and its prose in agreement: the same keys, numbers, and step numbers.
- When a simpler statement would be wrong, keep the correct one and explain it.
- Check the answers to check questions as carefully as the main text.

## Coverage

Put each item in the section where it matters. Leave one out only when the topic has nothing to say about it, and then say so in one line.

- The problem: the limit a simpler design hits, with numbers (a rate, a latency, a failure).
- Alternatives: each simpler approach and the specific reason it falls short.
- The mechanism, built in steps.
- Logical vs physical: how the concept is stored or run (files, keys, messages, processes). Name pairs that are easy to confuse, such as rule vs descriptor vs Redis key, or slot ownership vs replication.
- Non-functional requirements: how the mechanism meets latency, availability, consistency, durability, scale, memory, and operability targets.
- Settings and variants that matter, with their trade-offs.
- Failure modes: each failure, its cause, and the metric or alert that catches it.
- Limits: what the mechanism does not solve, what is approximate and what is exact, and which choices fail open or fail closed.
- Numbers: capacity math and the constants worth remembering.
- Interview use: when to bring the topic up, the questions interviewers ask, and what a staff-level answer adds.
- Terms: define each new term (slot, quorum, lease, shard) where it first appears, with an example and the reason it exists.

Keep a dependency's internals in its own note. A rate-limiter note uses Redis; Redis internals belong in a Redis note, linked. Include a lesson from an engineering blog only when it teaches a reusable pattern, and link the post inline.

## Note Shape

Foundation notes in `01-` to `09-` use this shape. Design-problem notes in `10-problems/` use the 13 writing beats from the ADR (see Curriculum) and every other rule in this file.

1. The prompt: one interview question in a quote block, the final architecture as one figure, and a pre-quiz of 4 to 6 questions, each tagged with the section that answers it.
2. Design sections: one numbered `##` section per step of the design, titled by what the step adds ("## 4. Flush to immutable SSTables"). The first is the simplest design that works. Each later section fixes the problem that the section above it ends on.
3. Incidents: one `###` per failure, named by its symptom, with one line of observable signal and a single-block `<details><summary>Cause and fix</summary>…</details>` that names the section holding the fix.
4. What this does not solve: the limits, and the choices that fail open or fail closed.
5. Interview Use: a table of interviewer questions with a good answer and what a staff answer adds, the problems that use the note, and the mistakes that cost points.
6. Quick Reference: one table or code block for lookup, one line per design section.
7. Related Notes.

Rules for the shape:

- Number top-level headings `## 1.`, `## 2.`. Do not use `v0` or `vK` labels, or "Beat", "Step", or "Lesson", in a heading. Sub-sections use `###` without numbers.
- The H1 is the plain name of the topic ("Replication", "LSM Trees"), with no subtitle.
- Keep a note under about 1,200 lines. Split a longer note by mechanism and link the parts.
- A "design X" walkthrough that applies many foundations belongs in `10-problems/`.

## Building on Earlier Sections

- Each design section adds to the design built so far. Its problem is the "Breaks when" alert of the section above, so do not restate that problem.
- Add a short recap only when a section depends on something far back in the note or in another note. State the one fact the section needs and link its source.
- Refer to other parts of the note by section number ("step 2 in section 4", "section 7 adds tombstones").

## Order Inside a Design Section

Use the parts that apply, in this order:

1. One line on what the section adds.
2. The figure.
3. The walkthrough: a step table keyed to numbered markers when the figure is dense, or labels on the figure when it is light.
4. The general rule, after the worked example. Add a second example when one example cannot show the rule, for example one Bloom filter, then a GET across ten files.
5. Napkin math in a `text` fence, next to the claim it supports.
6. At most one side note per `###` block: a `[!NOTE]`, `[!TIP]` or `[!WARNING]` alert on a related side topic, placed directly after the paragraph it comments on. Keep it to two sentences, about 200 characters. Longer material, or anything the section needs, is main content: write it as a paragraph or a table. An unrelated topic goes in its own note, linked. The rule from item 4 may be an `[!IMPORTANT]` alert; it is not a side note.
7. Check yourself: two or three single-block `<details>` questions with hidden answers. Each applies the mechanism to new numbers or a new key instead of asking for a definition.
8. A `[!CAUTION]` alert that starts "Breaks when:" and names the problem the next section fixes. The last design section has none.

One `###` block holds one idea. Split a block that explains two mechanisms.

## One Running Example

Carry one concrete example through the note when the topic allows it: the same keys, rates, and files in every section (for example `user:42` for a key that exists and `user:57` for one that does not). Do not force one where it would distort a section.

## Figures

The root `AGENTS.md` rules for diagrams still apply. In addition:

- Every mechanism gets a figure. The prose explains what the figure cannot show: what changed and why.
- When a mechanism grows across sections, redraw the same figure in each section. Draw the parts from earlier sections in grey and the parts this section adds in the accent colour, with a legend ("from section 3", "new here"). Do not use before/after pairs or toggles to show an addition.
- Put labels inside the figure. The prose under it names the change and refers only to elements the figure shows.
- Give each colour one meaning: the accent for new parts, orange for the highlighted path or a cost, green for a good outcome, and grey for existing parts. Do not repeat a colour's meaning with a second marker such as a "NEW" badge.
- Keep figure text at 14px or more in a figure 1200 units wide.
- Write every label, title and caption in the figure to the prose rules in the root `AGENTS.md`. Name what is on screen in the plainest words that fit: the key, the file, the step, the number. Do not write an abstract summary of what the figure proves ("four independent facts, each established by a different mechanism"), and do not use a clipped negation in place of a clause ("a key neither side sent"), which is the tailing-negation pattern.
- Run the AI-writing audit (`anthropic-skills:humanizer`, pattern list only) over a section's figure text and caption as part of writing that section, before you move to the next one. Do not leave it to a pass at the end of the note.
- Before you finish, remove any mark left from an earlier draft of the figure.

## Curriculum

Use `12-curriculum/01-adr.md` as the source of truth for the learning DAG and curriculum decisions.

- Keep notes in the numbered group folders listed in the ADR file layout: `01-request-path/` to `09-specialized-structures/` for foundations, `10-problems/` for design problems (B-nodes), `11-drills/`, and `12-curriculum/`.
- Put a new foundation in the group for the part of a system it covers, not by F-node number. Give it the next two-digit prefix in that folder, or a lower one when other notes there depend on it.
- Keep note-scoped assets in the note's folder, for example `04-storage/assets/<note-name>/`.
- When you add, move, or rename a note, update the table in `index.md`.
- Do not create a `calibration/` folder. Link external posts, papers, and talks inline from the note they support.
- Learn foundations to interview-ready depth first, then study problems by dominant invariant.
- Create topic notes one node at a time; do not create empty notes for every DAG node upfront.
- Use `12-curriculum/02-rubric.md` for exit criteria, drill standards, and staff signals. Every design-problem note includes the S1 to S5 staff signals from the rubric.
- Treat drills as gates. If a drill fails, update the prerequisite foundation or problem notes before moving on.
