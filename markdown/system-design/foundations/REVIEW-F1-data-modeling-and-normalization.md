# Review — F1 Data Contracts

Two notes reviewed against your eight criteria:

- `data-modeling-and-key-design.md` (1,319 lines)
- `normalization-and-denormalization.md` (1,638 lines)

Scoring legend: ✅ meets the bar · 🟡 minor fix · 🔴 needs work.

---

## 1. `data-modeling-and-key-design.md`

**Verdict: near-exemplary. Ship it after three small consistency fixes.**

| Criterion | Score | Notes |
|---|---|---|
| Complete | ✅ | Covers the full pipeline plus 8 worked examples, decision trees, 20 rapid-fire drills, a cheat sheet, and an interviewer-Q section. Nothing material is missing for F1. |
| Flowy / sequential | ✅ | Every section ends with a forward transition (*"the next move is…"*). Reads as one continuous argument, not stitched fragments. |
| No abrupt jumps | ✅ | Concepts are always motivated before they appear. |
| Credible voice / no AI slop | ✅ | Opinionated, grounded, first-person experience (*"failures I have watched at staff-level interviews"*). Concrete brand names used correctly. No filler. |
| 0→100 structure | ✅ | English requirement → access pattern → the loop → keys → indexes → denorm → cache → consistency → lifecycle → tenancy → worked examples → cheat sheet. Textbook ramp. |
| Intuitive / graphical | ✅ | Nine SVG figures referenced at the right beats; tables and ASCII diagrams carry the spectrum/tradeoff ideas well. |
| Interview-prep markdown | ✅ | Cheat sheet, decision trees, and rapid-fire drills are exactly what you skim the night before. Callout quotes pop the load-bearing rules. |
| DAG ordering | 🟡 | One real inconsistency — see below. |

### The three fixes

**(a) The 14-step loop contradicts the section walk order.** 🟡 This is the only substantive issue.

The printed loop (lines 100–114) and the cheat sheet (lines 1239–1241) both order:

> … PK → **secondary indexes (7)** → **partition (8)** → **sort (9)** → **hot keys (10)** → denorm …

But the actual section walk is: Primary Key → **Partition Key** → **Sort Key** → **Secondary Indexes**. The prose order is the *better* one (partition/sort are part of key design; an index is a projection built on top of them), so the loop and cheat sheet should be renumbered to match the prose, not the other way around. Right now a reader who memorizes the cheat sheet learns a different order than the one the article taught them.

**(b) Hot keys and Multi-tenancy are taught but missing from the loop.** 🟡 "Hot keys" (loop step 10) is never its own section — it lives inside Partition Key, which is fine, but then it shouldn't be a standalone numbered loop step that implies a standalone beat. Multi-tenancy gets a full section (16) and is called *"the last loop step,"* yet it appears in neither the 14-step loop nor the cheat sheet. Pick one: either add tenancy as step 15 everywhere, or stop calling it a loop step. Make the loop, the section order, and the cheat sheet tell the identical story.

**(c) Trailing whitespace.** Lines 1308–1319 are empty. Trim them.

### What to copy into other notes
- The closing **cheat sheet** + **"what the interviewer is actually grading"** pairing is the strongest interview-prep ending in the folder. It's the model for every other note.
- The *"name the invariant, name the mechanism, name the failure mode — in that order, in two sentences"* refrain gives the reader a reusable verbal template, not just facts.

---

## 2. `normalization-and-denormalization.md`

**Verdict: strong and intuitive, but the back half loops on one theme and the note lacks a skim-able ending.**

| Criterion | Score | Notes |
|---|---|---|
| Complete | 🟡 | Excellent on concepts, but missing a closing cheat sheet / rapid-fire summary like note 1 has. For interview prep that's a real gap (see below). |
| Flowy / sequential | 🟡 | Beats 1–9 build beautifully. Beats 10–12 circle the *same* SQL-vs-NoSQL comparison three times — the one place it stops being strictly progressive. |
| No abrupt jumps | 🟡 | One backward jump: normal-forms theory (Beat 9) lands *after* denormalization (Beats 5–8). See structural note. |
| Credible voice / no AI slop | 🟡 | Mostly grounded, but *"The unspoken truth:"* is used as a section-closer ~8 times. By the back half it reads as a template tic rather than a flourish. Vary it. |
| 0→100 structure | ✅ | The single-receipt example carrying live-vs-historical → functional dependency → grain → anomalies is one of the best opening ramps in the set. |
| Intuitive / graphical | ✅ | Heavy, well-placed Mermaid diagrams (renders natively). Arguably the most graphical note in the folder. |
| Interview-prep markdown | 🟡 | Good tables and the fill-in-the-blank sentence template are great. But there's no compressed reference card to review at a glance. |
| DAG ordering | 🟡 | See the Beat-9 placement below. |

### The main structural issue (DAG / no-abrupt-jumps)

The note's spine is: normalization intuition (Beats 1–4) → denormalization (5–8) → **back to normal-forms theory (9)** → NoSQL (10–12) → analytics (13) → failure/repair (14) → examples (15).

Beat 9 ("Normal Forms Without The Ceremony") is *normalization* material — 1NF/2NF/3NF/BCNF — but it's parked after the reader has already moved on to denormalization, cost, and source-of-truth. By your DAG rule (a dependency belongs before the section that needs its terms), normal forms depend only on functional dependency (Beat 2) and grain (Beat 3), so they're *eligible* to appear right after Beat 4. Two clean options:

- **Move Beat 9 to follow Beat 4** (anomalies → normal forms → then pivot to "when duplication is correct"). This keeps all normalization theory contiguous before the denormalization turn. Recommended.
- Or keep the placement but add one sentence at the top of Beat 9 explaining *why* it's deferred (*"now that you've felt the denormalization tradeoff, the textbook names are easy"*) so the backward jump is deliberate, not accidental.

### The redundancy issue (flowy/sequential)

Beats 10 ("Same Ideas In NoSQL"), 11 ("Copying Cost In NoSQL"), and 12 ("SQL Can Build Read Copies Too") all re-argue *one* point: copying cost is more explicit in NoSQL, but SQL can do it too, and the real axis is known-vs-evolving access patterns. Three beats, three SQL-vs-NoSQL tables. Tighten to two beats: one on *modeling around access patterns in NoSQL* (merge 10+11) and one on *SQL can build the same copies — so what actually differs* (12). You'll cut ~150 lines without losing an idea.

### The completeness gap (interview-prep)

Note 1 ends with a cheat sheet, decision trees, and 20 rapid-fire drills — the things you actually reread before an interview. Note 2 ends on worked examples and stops. Add a closing **"Cheat Sheet"** beat that compresses the whole note to one screen, e.g.:

```
DECIDE WHERE A FACT LIVES
  smallest key that determines it · at the grain where it's true exactly once

IS A COPY SAFE?
  same fact in 2 places  → dangerous (one owner + repair path)
  became a new fact      → snapshot/derived (fine)

DENORM CHECKLIST (must answer all)
  source of truth? · rebuildable? · who writes it? · max staleness? · repair job?

NORMAL FORMS AS DEBUG TOOLS
  1NF cell hiding a list · 2NF depends on part of composite key
  3NF non-key → non-key  · BCNF determinant isn't a key

DERIVED-VIEW PIPELINE
  durable input · idempotent projector · versioned writes · lag+drift metrics · replay
```

A 2–3 line **"what the interviewer is listening for"** close (mirroring note 1) would also raise it to the same bar.

### Smaller notes
- 🟡 Beat title "Failure Modes And Repair Playbook" duplicates a separate file name (`failure-modes-and-repair-playbook.md`). Harmless, but consider "Keeping Derived Views Honest" to avoid the collision.
- 🟡 Header style differs from note 1: this note surfaces `## Beat N: …` into the headings while note 1 uses clean descriptive headers. For a table-of-contents skim, descriptive headers ("Grain: One Fact, One Place") pop better than "Beat 3." Consider dropping the `Beat N:` prefix (keep the descriptive half) for consistency across F1.

---

## Cross-note consistency (since both are F1)

| Dimension | Note 1 | Note 2 | Recommendation |
|---|---|---|---|
| Heading style | Descriptive | `Beat N: …` | Standardize on descriptive |
| Closing reference card | Cheat sheet + interviewer Q | none | Add one to note 2 |
| Recurring rhetorical device | varied | `The unspoken truth:` ×8 | Vary note 2 |
| Diagrams | SVG assets | Mermaid | Both fine; no change needed |

Both notes are genuinely high quality — human-voiced, well-motivated, and structurally sound. Note 1 is essentially a model for the folder. Note 2 needs only the Beat-9 move, a trim of the 10–12 redundancy, and a closing cheat sheet to reach the same bar.
