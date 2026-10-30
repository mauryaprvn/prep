# System Design Note Instructions

These rules apply to every note under `markdown/system-design/`, in every subfolder. Do not add an `AGENTS.md` to a subfolder; change this file instead. The root `AGENTS.md` still applies, and this file wins where the two differ.

## What a Note Is

A note is a tutorial that a student writes as study material. The student is a software engineer with about ten to eleven years of experience who is learning for career growth and preparing for staff-level roles. Assume programming experience, but teach unfamiliar domain concepts before relying on them. A reader learns the topic from the note on first read and comes back to it at any time.

A note has three goals, in this order. When two of them conflict, the earlier one wins.

1. Correct: every fact, number, default, figure, and answer is right.
2. Coherent and simple to read: the reader can follow the mechanism and its consequences without repeated interruptions.
3. Complete within scope: cover the stated learning objective and the relevant items in Coverage below. Move supporting detail out of the main explanation when it interrupts learning.

The shape and figure rules serve these goals. Do not add a diagram, calculation, quiz, or subsection merely to satisfy a template.

## Correctness

- Check every number, default, and limit against the official documentation or the source code of the system it describes. When a default changed between versions, name the version ("the default since RocksDB 8.4").
- Verify every calculation included, its assumptions, and its units. This is a correctness requirement for selected calculations, not a requirement to add math to every section.
- Never use a mechanism before the section that adds it. A section counts only what exists so far: a section about filters counts a pile of files, because levels arrive in a later section.
- Keep a figure and its prose in agreement: the same keys, numbers, and step numbers.
- When a simpler statement would be wrong, keep the correct one and explain it.
- Check the answers to check questions as carefully as the main text.

## Coverage

Use these items as a relevance checklist, not a mandatory section inventory. Include an item where it helps explain the mechanism, prevents a likely misconception, or changes a meaningful design decision. Omit irrelevant items without adding a sentence about their omission. Do not enumerate every variant, setting, or failure just because it exists.

- The problem: the limit a simpler design hits. Add numbers when they establish that limit or affect the design decision.
- Alternatives: each simpler approach and the specific reason it falls short.
- The mechanism, built in steps.
- Logical vs physical: how the concept is stored or run (files, keys, messages, processes). Name pairs that are easy to confuse, such as rule vs descriptor vs Redis key, or slot ownership vs replication.
- Non-functional requirements: how the mechanism meets latency, availability, consistency, durability, scale, memory, and operability targets.
- Settings and variants that matter, with their trade-offs.
- Failure modes: the important failures, their causes, and the metrics or alerts that catch them.
- Limits: what the mechanism does not solve, what is approximate and what is exact, and which choices fail open or fail closed.
- Numbers: capacity math and constants that affect a conclusion. Do not calculate quantities merely because they can be calculated.
- Interview use: when to bring the topic up, the questions interviewers ask, and what a staff-level answer adds.
- Terms: explain the operation in plain language before introducing its technical name. Define necessary terms where they first appear. Introduce one representative algorithm name when recognition is useful; add alternatives only when their differences affect a decision. Do not invent substitute names for established terms.

Keep a dependency's internals in its own note. A rate-limiter note uses Redis; Redis internals belong in a Redis note, linked. Include a lesson from an engineering blog only when it teaches a reusable pattern, and link the post inline.

## Continuity and Detail

- Build the main explanation around one concrete question or running example. Each paragraph explains what happens, why it happens, or why the next concept is needed.
- Keep a detail in the main explanation only if the reader needs it to understand the mechanism, avoid a likely misconception, or make a meaningful design decision. Put useful field inventories, algorithm variants, policy schedules, and command walkthroughs in optional reference material or a separate linked note.
- Teach the mental model before implementation commands. Put a runnable lab after the conceptual walkthrough when hands-on work is useful.
- Use calculations when their result changes a conclusion, such as a capacity limit or an exposure window. State straightforward scaling relationships in prose; do not add pair-count or renewal arithmetic when the conclusion is already clear.
- Explain straightforward facts in a paragraph. For example, a server needs a separately provisioned shared secret for each client; that fact alone does not need a many-to-one diagram.
- Before finishing, read the main explanation continuously across headings. Check that new terms have been taught, the running example remains recognizable, and quizzes, callouts, reference details, or repeated summaries do not interrupt the reasoning.

## Writing Style: ASD-STE100

Write note prose in ASD-STE100 Simplified Technical English. Target about 80%
compliance; apply the writing rules, not the full approved-word dictionary.
When a rule makes a sentence stiff or hard to follow, break the rule. Prose must
read like one engineer who explains the design to another.

- Keep descriptive sentences to 25 words or fewer. Keep instructions to 20 words or
  fewer and start them with the verb.
- Use active voice and simple tenses: present, past, or future.
- Do not use `-ing` verb forms. Technical names such as "running sum" are allowed.
- Use one term for one concept. Define it once where it first appears and do not use
  synonyms later.
- Keep noun clusters to three words or fewer. Keep articles such as `the` and `a`.
- Keep paragraphs to six sentences or fewer.
- Treat type names in backticks as technical names; vocabulary rules do not apply to
  them. Apply the prose rules to figure labels too.
- A check-yourself answer, table cell, or incident cause must make sense without its
  surrounding paragraph.
- Put one idea in each bullet or table cell, in two sentences or fewer.
- Do not use em dashes. Use a full stop or a comma.

## Note Shape

Foundation notes in `01-` to `09-` use this as a default organization, adapting or omitting parts that do not help the learning objective. Design-problem notes in `10-problems/` use the 13 writing beats from the ADR (see Curriculum) and every other rule in this file.

1. The prompt: one concrete learning or interview question in a quote block. Add an overview figure only when it helps orient the reader. A pre-quiz is optional; do not front-load unfamiliar terminology before the explanation.
2. Design sections: numbered `##` sections for coherent stages of understanding, titled by what each adds ("## 4. Flush to immutable SSTables"). Start with the simplest relevant design. Later sections resolve a demonstrated limitation or introduce a clearly stated additional requirement; do not split every small fact into its own section.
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

- Each design section builds on what the reader already understands. Use a short prose bridge to explain the remaining limitation or the additional requirement that motivates the next section.
- Distinguish a missing guarantee from an optional extension. For example, mTLS adds client identity when a system requires it; its absence does not make ordinary server-authenticated TLS a broken design.
- Add a brief recap when it helps connect the reasoning, without repeating a full explanation. Link prerequisite material from other notes.
- Refer to other parts of the note by section number ("step 2 in section 4", "section 7 adds tombstones").

## Teaching Within a Design Section

Choose the structure that makes the explanation easiest to follow. These are tools, not required slots or a fixed sequence:

- Explain the mechanism with connected prose and a concrete example; derive the general rule once the reader has enough context.
- Add a figure only when it clarifies relationships, sequence, or state that prose alone makes difficult. Use numbered walkthroughs for dense figures, not for simple ones.
- Add a second example only when it teaches something the first cannot.
- Place any necessary napkin math beside the claim it supports, using a `text` fence when that makes the calculation easier to follow.
- Use callouts sparingly for a rule or failure the reader might otherwise miss. Keep supporting asides short; put longer optional material after the main explanation or in a linked note.
- Place application questions after a coherent group of concepts, with hidden answers in single-block `<details>` elements. There is no per-section question quota. Do not repeat pre-quiz questions verbatim simply to fill a section.
- Use a "Breaks when:" caution only for an actual failure with a consequence worth highlighting. Ordinary transitions and optional extensions belong in prose; do not manufacture a failure to connect sections.

Keep related ideas together when separating them would interrupt the explanation. Add a `###` heading when it helps the reader navigate a distinct subtopic, not for every small fact.

## One Running Example

Carry one concrete example through the note when the topic allows it: the same keys, rates, and files in every section (for example `user:42` for a key that exists and `user:57` for one that does not). Do not force one where it would distort a section.

## Figures

The root `AGENTS.md` rules for diagrams still apply. In addition:

- A mechanism gets a figure only when the visual makes it substantially easier to understand. Omit figures that restate a simple paragraph. The prose explains the reasoning and consequences the figure cannot show.
- When another figure is needed as a mechanism grows, reuse the layout so the reader can recognize existing parts. Draw earlier parts in grey and additions in the accent colour, with a legend ("from section 3", "new here"). Do not redraw an unchanged diagram at every section or use before/after pairs or toggles merely to show an addition.
- Put labels inside the figure. The prose under it names the change and refers only to elements the figure shows.
- Give each colour one meaning: the accent for new parts, orange for the highlighted path or a cost, green for a good outcome, and grey for existing parts. Do not repeat a colour's meaning with a second marker such as a "NEW" badge.
- Keep figure text at 14px or more in a figure 1200 units wide.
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
