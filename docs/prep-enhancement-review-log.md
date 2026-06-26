# Prep Enhancement Review Log

Tracking ledger for the "progressive-learning enhancement" pass over `prep/markdown/**/*.md`. One row per file touched. Update after every reviewer round and after every owner directive.

## How to read this page

- **One file per run.** Each session picks one random `.md`, layers it (Phase 1 → 4 running example, diagrams, transitions), commits to a Claude branch, and notifies the owner.
- **Review state machine.** `drafted → posted-for-review → comments-received → revised → approved → merged`.
- **Reviewer rounds.** Append each round under the file's row instead of overwriting. Keeps a paper trail of what changed and why.
- **Owner directives override reviewer suggestions.** If they conflict, log both and follow the owner.

## Editing protocol

1. Pick one file at random from `prep/markdown/**/*.md` that is not already `approved` or `in-progress`.
2. Add or update a row in the Files Processed table below before starting edits.
3. Make edits on branch `claude/serene-pasteur-7n3e6n` (or the branch named in the session prompt).
4. Push, then PushNotification the owner with the branch + file.
5. Wait for review. When comments arrive, append a Round entry under that file's section.
6. Apply the agreed changes, push, update state, repeat until `approved`.

## Files Processed

| # | File | State | Branch | Last updated | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | `markdown/system-design/distributed-rate-limiter-hld.md` | merged | `claude/serene-pasteur-7n3e6n` → `main` | 2026-06-26 | PR #185 merged (squash). Open questions still pending owner decision — see Round 1 below |
| 2 | `markdown/system-design/foundations/partitioning-and-sharding.md` | in-progress | `claude/laughing-ramanujan-ekejut` | 2026-06-26 | Drafting Phase 1–4 walkthrough using "Acme Orders" running example. Notify owner once pushed |

## Per-file Review Threads

### `markdown/system-design/distributed-rate-limiter-hld.md`

**Improvements made (Round 1, 2026-06-26):**
- Inserted a new "Progressive Walkthrough — From 1 Server to 1M RPS" section between *Staff-Level Assumptions* and *Core Entities*. Four labeled phases using a single running example (Pixie photo-sharing API) — 1K → 100K → 10M → 100M users.
- Each phase states: (a) what we want, (b) the simplest correct solution, (c) what breaks at the next scale step, (d) a Mermaid diagram showing the architecture for that phase.
- Phase 2 includes the conceptual Redis Lua script so the atomicity claim is visible, not hand-waved.
- Added a four-phase summary table up front so a reader can locate themselves before diving in.
- Wrote one-sentence bridges into *Recommended Architecture*, *Algorithm Choices*, *Policy Composition*, *Hot Keys*, *Consistency Model* — each ties the next section back to a phase the reader just lived through.
- Added a final "Mental Models To Carry Away" block (three compressed pictures) before *Common Pitfalls*.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Open questions for reviewer:**
- Is Pixie the right running example, or should we reuse a more interview-canonical product (e.g., a stand-in for Stripe / Twitter)?
- Should Phase 4's diagram replace the existing static SVG, or sit alongside it?
- Mermaid renders inline in GitHub but not in the PDF export pipeline — confirm whether to also commit static SVG fallbacks for the four new diagrams under `assets/distributed-rate-limiter-hld/`.

**Round 1 comments received:** Owner accepted without inline comments and asked for merge directly (2026-06-26).

**Round 2 changes:** _(none required for merge)_

**Final approval:** Merged via PR #185 (squash) into `main` on 2026-06-26. Open questions above remain pending — answer them on the next file's first pass and backfill any retroactive edits here if a decision contradicts what shipped.

## Standing reviewer-feedback patterns to apply on future files

_Empty until first round of reviews comes back. Once patterns repeat across files (e.g., "always commit static SVG alongside Mermaid"), promote them here so the next file's first pass already incorporates them._

| Pattern | Source file | Decision date | Apply to |
| --- | --- | --- | --- |
| _none yet_ | — | — | — |

## Open follow-ups across the prep folder

- [ ] Decide on a single running-example "world" (Pixie? A unified mythical company?) so cross-file links feel coherent.
- [ ] Confirm whether Mermaid is rendered in the PDF pipeline or whether each diagram needs a static SVG twin.
- [ ] Consider a top-level `prep/README` callout pointing readers to the four-phase structure as the canonical reading order for HLD files.
