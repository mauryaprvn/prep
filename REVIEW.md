# Prep-folder Enhancement Log

> Reference page maintained by the enhancement agent. One row per file processed; update on every pass with what changed, what reviewers said, and what needs another spin. Do **not** delete rows — mark them `superseded` or `re-worked` instead so the audit trail survives.

## How to read this page

| Column | Meaning |
| --- | --- |
| Date | UTC date of the enhancement pass |
| File | Repo-relative path processed |
| Branch | Branch where the change lives before merge |
| Status | `draft` → awaiting review, `reviewed` → owner feedback in, `merged`, `re-worked`, `superseded` |
| Reviewer(s) | Owner(s) who reviewed |
| Notes | One-line summary of the change |

---

## Enhancement runs

| Date | File | Branch | Status | Reviewer(s) | Notes |
| --- | --- | --- | --- | --- | --- |
| 2026-07-08 | `markdown/system-design/data-structures-for-scale/bloom-filters.md` | `claude/laughing-ramanujan-9kixq6` | draft | _pending_ | Added 4-phase running crawler example (1K→10M→1B→100B), 10+ Mermaid diagrams, tuning-cost table with wasted-lookups column, saturation/hash/merge failure-mode table, recap flow. All original prose + Go implementation preserved verbatim. |

---

## Per-file review threads

### `markdown/system-design/data-structures-for-scale/bloom-filters.md` — 2026-07-08

**What changed (structural):**

- **New §0 — Running example roadmap** with a phase-progression Mermaid.
- **New §1–§3 — Phase 1 / Phase 2 / Phase 3** progressive scale-up (1K → 10M → 1B URLs), each with the pain point that forces the next design.
- **Renumbered original journey map → §4** with a "Phase where it earns its keep" column added.
- **§5 (was §3) invariant** — added a `key → k-hashes → bit array` Mermaid schematic.
- **§6 (was §4) insert** — added a concrete `m=16, k=3` ASCII trace showing two URLs sharing bit 6.
- **§7 (was §5) query** — added the same trace continued with a false-positive walkthrough + sequence diagram of the crawler consulting the Bloom filter then falling through to the source of truth.
- **§8 (was §6) one-sided error** — added the "where does the FP land?" table and called out the classic *inverted-question* trap for the crawler use case.
- **§9 (was §7) sizing math** — derived the 1.2 GB / k=7 headline number in full instead of citing it; added the `p vs k` valley chart to make "optimal k" intuitive.
- **§10 (was §8) Go implementation** — kept the code verbatim; added a paragraph explaining *why* Kirsch–Mitzenmacher double-hashing is safe (pairwise independence + one hash pass).
- **§11 (was §9) tuning table** — added a `Wasted lookups / sec at 1M QPS` column so the reader sees the operational cost of each `p`.
- **New §12 header** transitioning explicitly into Phase 4 (100B URLs, sharded fleet); added a fleet + gossip Mermaid on top of the existing SVG.
- **§13 (was §11) variants** — reshaped the bullet list into a comparison table with a "Crawler scenario that forces it" column, plus a Mermaid taxonomy diagram.
- **§14 (was §12) production** — added the generic "Bloom in front of expensive op" Mermaid.
- **§15 (was §13) failure modes** — reshaped into a symptom/root-cause/mitigation table; kept the saturation deep-dive as prose.
- **§16 (was §14) interview framing** — added §-references so the reader can jump to the source section for each Q&A.
- **New §17 recap** — end-of-note phase-progression diagram tying the whole story together.

**What did NOT change:**

- Every sentence of the original Go implementation (unchanged code, unchanged comments).
- The four SVG assets (`01-insert.svg` … `04-union.svg`) are still referenced in place.
- The core narrative claims, formulas, and numbers.

**Open review questions for the owner:**

1. **Phase framing** — do you want the phase labels tied to a *different* running example (e.g. dedup in a data warehouse, or Chrome Safe Browsing) if that's closer to your interview corpus? The crawler was chosen because it's the canonical Bloom filter set-up in the original file.
2. **Depth of the "inverted question" trap in §8** — I called out that the raw crawler formulation puts the FP on the data-loss side and that you should reframe it. Do you want that expanded into its own worked design (a Bloom-plus-authoritative-store two-tier), or is the paragraph enough?
3. **Mermaid vs SVG** — new diagrams are Mermaid (renders natively on GitHub; source-controllable). The four legacy SVGs stayed. Want everything unified as SVG, or unified as Mermaid, or the current hybrid?
4. **`xychart-beta` for the p-vs-k valley** — this is a GitHub-supported but still-labeled-beta Mermaid feature. If your rendering pipeline is stricter, I'll swap it for an ASCII line-plot.
5. **Cross-link accuracy** — I linked to `../foundations/data-modeling-and-key-design.md` for "consistent hashing" context; please confirm that's the right sibling doc for that topic in your repo. If there's a dedicated consistent-hashing note, I'll relink.

**Next candidate file (if approved to proceed):** `markdown/system-design/data-structures-for-scale/geospatial-indexing.md` — same structure lends itself well to phase layering (single-city Uber → multi-region → global geohash sharding).

---

## Change-log conventions

- One heading per file, per pass. If a file is re-worked after review, add a **new** dated subheading below the original, do not overwrite.
- Cite section numbers as they appear in the *current* file for every claim, so a reviewer can jump straight to what changed.
- If a reviewer requests a rollback of a specific change, note it under the file's thread and mark that change `reverted` — do not delete the original description.
