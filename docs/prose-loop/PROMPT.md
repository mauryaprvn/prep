# The prose loop

This file is the procedure for one run. The writing rules are not here: they
are in the root `AGENTS.md` and in the `AGENTS.md` of the folder being edited.
Read those first, and follow their stated precedence. Where this file and an
`AGENTS.md` disagree, `AGENTS.md` wins, and the disagreement is a bug in this
file worth reporting.

Scope: `markdown/system-design` and `markdown/dsa`, excluding any `AGENTS.md`
and any file named `audit*.md`. Work on branch `prose/loop`. Never push to
`main`, open a pull request, or merge this branch into `main`.

## What the loop is trying to do

Prose reads as machine-written for two reasons, and each has its own mechanism
here.

The first is sameness. The same sentence shapes repeat across notes at rates a
person would not produce. One note cannot show this, which is why the loop has
two run modes and why `tics` compares the corpus against its own past.

The second is hollowness: sentences that frame, announce or praise the
explanation instead of explaining. No count detects this. A reader does.

Nothing in this procedure tries to make the writing sound human. That is what
produces a manufactured voice. Both mechanisms only remove things.

## Before anything

```
git fetch origin
git checkout prose/loop
git merge --no-edit origin/prose/loop
git merge --no-edit origin/main
```

Never rebase. Preserve unrelated working-tree changes; if they block a safe
merge, report the obstruction and stop.

If a merge conflicts: follow `main` for any note it renamed, deleted or
restructured, keep prose improvements that still apply, and do not guess when a
conflict needs a decision about technical content. Resolve what you can, commit
the merge, push, then stop and report. A conflicted merge is a whole run.

## Choosing the run mode

```
python3 scripts/prose.py eligible --limit 15
```

**Pattern run.** Take one construction across many notes in one chapter, for
example every bold-lead sentence in `10-problems`, every section opening in
`09-specialized-structures`, or every transition sentence between sections.
Prefer this mode. Seeing thirty instances together is the only way to notice
that four of them are the same shape, and that is where sameness is made.
Cap a pattern run at one chapter so the diff stays reviewable.

**Note run.** Take one note when its problems are structural and local: the
order of sections, an opening that delays the explanation, a Quick Reference
table that no longer matches the headings, a figure out of step with its prose.
Pick the top of the eligible list unless a later note has a structural problem
the counts cannot see. Never skip a hard note for an easier one.

## Doing the work

Read whole sections, not matched lines. Record the starting hash and signal
counts (`prose.py hash`, `prose.py signals`) as evidence for the report.

Read `docs/prose-loop/REJECTED.md` before editing. It holds real pairs from this
repository: the construction the owner cut, and the sentence written in its
place. A list of banned shapes leaves a run free to invent the next habit, and
these pairs are what it should reach for instead.

Structure before sentences. A heading names its subject. A table makes a
comparison or a lookup easier. A question requires reasoning or exposes a
likely misunderstanding. A warning names a specific failure and its
consequence. Anything else of that shape is scaffolding and goes.

Then sentences, edited for what they mean. Make actors, actions, conditions and
consequences explicit. Keep deliberate repetition and established terminology,
including terms with figurative origins. Prefer the smallest edit that solves
the problem; a clearer explanation may be longer.

Preserve conditions, exceptions and quantifiers; the difference between may,
usually and must; ordering, units, formulas and complexity bounds; worked
examples and figure references; and every guarantee with the assumption it
rests on. Leave fenced code, formulas, SVG, image paths, tab syntax and alert
markers alone.

Do not invent motivations, incidents, benchmarks or claims about industry
practice. Use the examples already there. If a technical claim looks wrong,
write it to `docs/prose-loop/TECHNICAL-FLAGS.md` and leave the text alone. A
prose pass never silently corrects content.

If headings change, repair references inside the note, its Quick Reference
table, and incoming links elsewhere in the repository. Reference repairs are
not a second note.

## Verifying

Read every edited section again in full, with the sections around it. Check
that terms arrive before they are needed, that no edit introduced repetition, a
contradiction or a dangling reference, that examples still support the claims
beside them, and that links resolve.

Recount the signals. Explain any that remain on purpose, because they are valid
technical usage or they help the reader. Every em dash outside protected
content goes.

Then run the corpus check, which is the part no single note can do:

```
python3 scripts/prose.py tics
```

Anything it reports is a shape this loop has been adding. Append a row to the
Candidates table at the end of `docs/prose-loop/REJECTED.md`, with its counts
and the date.
Promotion from candidate to a rule in `AGENTS.md` is the owner's call, not a
run's: a loop that edits its own constraints will eventually edit them to make
itself pass.

A full reading is what completes a run. Counts cannot complete one, and a
count of zero does not mean the prose reads well. If you cannot finish, finish
whole sections, commit them, report the work as partly done, and write no log
row.

## Recording

One row per note whose reading was finished:

```
python3 scripts/prose.py log <path> --pass N --outcome edited --notes "..."
```

`--pass` is how many completed readings that note has had, so a shrinking diff
from pass to pass is visible. Outcomes are `edited`, `no change` or `partial`.
The hash is taken from the file as it stands, so it must be written after the
last edit.

## Committing

Stage only the notes edited, the reference repairs they forced, the log, and
`REJECTED.md` or `TECHNICAL-FLAGS.md` if they gained a row. Never `git add -A`.
Read the staged diff before committing. Then:

```
git push origin prose/loop
```

Report three lines: what was edited and the main improvement; before and after
counts, what was verified, and any technical concern left for review; whether
the run finished, and the commit and push status.

## Not built yet

- The per-note comprehension questions, stored beside each note and answered by
  a cold reader after every pass, so a pass that cleans up sentences and
  removes the one that made a condition make sense fails a test.
