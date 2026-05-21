# Spec-Driven Development with AI

*A practical tutorial from a staff engineer who integrates AI into a production codebase — written for someone doing this for the first time.*

---

## Stop authoring code

For your whole career the loop has been the same. You get a task, you write the code, a colleague reads your diff line by line and approves it. The unit of work you produce is lines of code. The unit of review is the diff. Everything — your tooling, your estimates, your team's definition of "done" — is built on that loop.

AI breaks it. Not gently.

A model can emit a correct-looking 600-line change in the time it takes you to read the ticket. If you keep the old loop you get exactly two outcomes, both bad. Either you slow down and author-and-review every line at human speed — and the AI's speed buys you nothing — or you skim the diff, trust the vibes, and approve code no human actually verified. The first wastes the tool. The second is how broken code reaches production with three approvals on it.

The mistake underneath both is treating **code** as the thing you author. It isn't anymore. The thing you author is the **spec** — the precise statement of what the change must do, what it must not do, and how anyone will know it is correct. The code is now a build output, the way a compiled binary is a build output. You do not hand-review a binary; you review the source it came from. Spec-driven development applies that same idea one level up: the spec is the source, the code is the build.

That single move rearranges the whole loop.

| | Old loop | Spec-driven loop |
|---|---|---|
| You author | Code | The spec |
| AI authors | Nothing, or autocomplete | Code, from the spec |
| Humans review | The diff, line by line | The spec — and the code's *conformance* to it |
| Source of truth | The code | The spec |

Read the division of labor in that table as a contract. **You own intent** — what to build and how correctness is judged; that never leaves a human. **The AI owns translation** — turning intent into code. **Review owns conformance** — proving the translation is faithful. Three jobs, cleanly separated. This scales where the old loop didn't because the human-authored artifact — the spec — stays small and stays roughly constant in size whether the AI emits 60 lines or 6,000. You scaled the AI's output without scaling the thing a human has to write and reason about.

None of this works on faith. A spec vague enough to be quick to write is vague enough for the AI to satisfy with wrong code — and now you have moved the ambiguity, not removed it. So the rest of this tutorial is mechanics: what a real spec looks like, how to drive generation from it, and — the part most teams get wrong — what code review becomes when the diff is no longer the thing you are really reviewing.

---

## Walk one feature end to end

Abstract loops are easy to nod along to and impossible to act on. So here is one real feature, start to finish.

**The feature:** payments are occasionally double-charged when a flaky client retries a `POST /payments` request. The fix is idempotency — a client sends an `Idempotency-Key` header, and a key it has used before returns the original result instead of charging again.

Here is the whole loop. Seven stops. Watch where the humans are.

```mermaid
flowchart TD
    T[1 · Ticket<br/>raw intent] --> S[2 · Spec<br/>human writes it]
    S --> SR{3 · Spec review<br/>human}
    SR -- changes --> S
    SR -- approved --> G[4 · Generate<br/>AI writes code + tests]
    G --> V{5 · Verify<br/>machine gates}
    V -- red --> G
    V -- green --> CR{6 · Conformance review<br/>human}
    CR -- spec was wrong --> S
    CR -- approved --> M[7 · Merge<br/>spec + code + tests together]
```

**1 · Ticket.** What lands in your queue: *"Clients are double-charging on retries — add idempotency to POST /payments."* That is intent, and it is nowhere near precise enough to build from. What counts as "the same request"? How long is a key valid? What happens if the same key arrives with a *different* body? The ticket asks none of this. Turning it into something answerable is the first real work.

**2 · Spec.** You — a human — write the spec. Roughly thirty minutes. It states the interface (the `Idempotency-Key` header and its format), the behavior as a list of acceptance criteria (*same key + same body within 24h → return the stored response, no second charge*; *same key + different body → 422*; *no key → behave exactly as today*), the constraints (keys in Redis, 24h TTL), and the non-goals (*not* solving cross-region replication; *not* deduplicating at the database layer). The spec file is committed to the repo, in the same change as everything that follows. This half hour is the most leveraged time in the loop — every later stage inherits its precision or its sloppiness.

**3 · Spec review — the new, cheap one.** Before a single line of code exists, a reviewer reads the spec. They hunt for ambiguity and missing cases, not style. A good reviewer asks: *"You said same-key-different-body returns 422 — what about same key, same body, but the original request is still in flight?"* That is a real gap. Catching it here costs a one-line edit to the spec. Catching it after generation costs a regenerate; catching it in production costs an incident. This review stop did not exist in the old loop, and it is the highest-return five minutes on the board.

**4 · Generate.** With an approved spec, the AI writes the implementation *and* the tests — the tests come straight from the acceptance criteria. You drive this; the output is an ordinary diff. The AI is doing translation, nothing more. If the spec said "422 on body mismatch," there is now code and a test for exactly that.

**5 · Verify — machines first.** Before any human looks at the diff, deterministic gates run: it compiles, it lints, the type-checker passes, the new tests pass, and — critically — the *entire existing suite* still passes. A red gate loops straight back to generation. No human spends attention on a candidate a machine can already prove is broken.

**6 · Conformance review.** Now a human reads the code — but the question has changed. It is not *"is this how I would have written it?"* It is *"does this faithfully implement the spec, and does the spec still look right with real code in front of me?"* The reviewer reads the spec and the diff together: every acceptance criterion should map to code and to a test. Sometimes seeing the implementation reveals the *spec* was wrong — that is allowed, and it loops back to stage 2, not stage 4.

**7 · Merge.** The spec, the code, and the tests land as one unit. The spec is not thrown away — it stays in the repo as durable, version-controlled documentation of *why* the code is shaped this way. The next person to change idempotency starts by editing the spec.

Step back and look at where the humans actually were: stage 2 (writing the spec), stage 3 (reviewing the spec), stage 6 (reviewing conformance). Three human touchpoints, and not one of them is "type out the implementation." The typing — the part that used to *be* the job — is now the one stage with no human in it at all.

That is the map. Every later beat zooms into one stop on it. The two stops that decide whether the whole thing works are the spec itself and the two review gates — so that is where we go next.

---

## Anatomy of a real spec

Everything so far has talked *about* the spec. Here is one. This is the actual file the engineer in stage 2 wrote for the idempotency feature — a markdown file, committed to the repo at `specs/payments-idempotency.md`.

```markdown
# Spec: Idempotency for POST /payments

## Problem
Clients retry POST /payments on network timeouts. Each retry currently
creates a new charge, double-charging the customer. Retried requests
must return the original result instead of charging again.

## Interface
New optional request header: `Idempotency-Key`.
- Format: client-generated string, 1–255 chars, charset [A-Za-z0-9_-].
- Scope: unique per authenticated account.

Response behavior:
- First request with a key: processed normally; the response is stored.
- Replay (same key, same body): the stored response is returned verbatim,
  including the original status code, plus header `Idempotency-Replayed: true`.
- Conflict (same key, different body): 422, body
  {"error": "idempotency_key_reused"}. No charge is made.
- In-flight (same key, original still processing): 409, body
  {"error": "idempotency_request_in_progress"}. No charge is made.
- Malformed key (violates format above): 400. No charge is made.
- No key: behavior is byte-identical to today; no new code path is taken.

## Acceptance criteria
Each line is a test.
1. POST with a fresh key -> charge created, 201, response stored.
2. Repeat (1), same key + same body -> original 201 returned,
   `Idempotency-Replayed: true`, exactly one charge exists.
3. Same key + different body -> 422 idempotency_key_reused;
   still exactly one charge from criterion 1.
4. Same key while criterion-1 request is still in flight -> 409
   idempotency_request_in_progress; no second charge.
5. Key containing an illegal character -> 400; no charge; key not stored.
6. Two different accounts using the same key string -> both succeed
   independently.
7. POST with no Idempotency-Key header -> identical to current behavior.
8. A key first seen more than 24h ago -> treated as fresh.

## Constraints
- Storage: Redis. Key shape `idem:{account_id}:{key}`. TTL 24h from first write.
- Stored value: HTTP status, response body, and a SHA-256 hash of the request
  body for conflict detection. Do not store the raw request body.
- The claim step (criteria 2–4) must be atomic: claim the key with a single
  Redis `SET key value NX` before processing begins.
- The idempotency check adds < 5ms p99 to requests that carry a key.
- No change to the existing charge logic.

## Non-goals
- Cross-region replication of idempotency keys. Single region only.
- Idempotency for any endpoint other than POST /payments.
- Database-level deduplication. Redis is the only store.
- Deleting keys before TTL expiry.

## Open questions
None. (The in-flight case, criterion 4, was added during spec review.)
```

That fits on two screens. A newcomer's instinct is that this looks too short to be a "real" spec — it is exactly the right length, because every section earns its place. Go through them.

**Problem** states *why*, in three sentences, and never drifts into *how*. The most common newcomer mistake is writing the solution here ("add a Redis-backed key store..."). Don't. The problem section exists so a reviewer — and the AI — can tell whether the rest of the spec actually solves the right thing.

**Interface** is the contract surface, and it is brutally exact: the header name, the legal charset, every status code, every error body. Vagueness here ("return an error on bad input") is the single biggest source of wrong generated code, because the AI will cheerfully invent a plausible-but-wrong answer to every question you left open. If a behavior is observable from outside the system, it is pinned here.

**Acceptance criteria** is the heart of the spec, and the line above it — *"Each line is a test"* — is the rule that makes the whole method work. Every criterion is a concrete, observable fact: an input, an action, a checkable result. "Handles retries gracefully" is not a criterion; criterion 2 is. This section does double duty — it is what the AI generates tests from in stage 4, and it is the checklist a reviewer runs down in stage 6. Notice criterion 4, the in-flight case: that is the gap the spec reviewer caught back in stage 3, now a permanent, tested line. And criterion 6, two accounts sharing a key string, is the kind of case a loose spec silently omits — and a loose spec's omission becomes the AI's guess.

**Constraints** bounds the solution space. Acceptance criteria say *what is true from outside*; constraints say *what the inside is allowed to do* — storage, key shape, latency budget. The critical one here is atomicity: "claim the key with a single `SET ... NX`." Leave that out and the AI may write a read-then-write check with a race between the two, which passes every test on a quiet machine and double-charges under load. That leads to the one rule that keeps a spec from becoming pseudo-code: **pin a decision only where the wrong choice is a correctness bug.** Atomicity, key shape, TTL — pinned, because a wrong choice is a defect. Variable names, file layout, helper structure — left free, because any reasonable choice works. The spec constrains correctness and nothing else.

**Non-goals** is the most skipped section and one of the most valuable. It tells the AI — and every reviewer — what *not* to build. Without "cross-region replication: non-goal," a capable model may helpfully add region-sync logic nobody asked for, and now your reviewer is reading 200 lines of correct-looking code for a feature that does not exist on the roadmap. Non-goals turn scope creep from a judgment call into a spec violation you can point at.

**Open questions** must be empty before the spec is approved. A spec with a live open question is not done — it is a spec with a hole the AI will fill by guessing. The note here is deliberate: it records that criterion 4 came out of review, so the history of the decision lives with the spec.

Pull it together into a test you can apply to your own first spec: **it is tight enough when every acceptance criterion is a test, every constraint rules out a specific wrong implementation, and nothing in the file pins a decision that does not affect correctness.** Hit that bar and the AI has no room to be wrong in a way that matters; miss it and you have written a wish, not a spec.

This file is now ready to do two jobs — be generated from, and be reviewed. The next beat is the one you have been waiting for: the review process this spec makes possible.

---

## The spec review gate

In the old loop, review happened once, at the end, on the diff. Spec-driven development splits review into two gates — and the first one, reviewing the spec before any code exists, is the one that does not feel like review at all, because there is nothing executable to look at. It is also, minute for minute, the most valuable review your team will do.

The leverage is lopsided for a simple reason. Take one defect — the spec never said what happens when the same key arrives while the first request is still in flight — and price it by when it is caught:

| Caught at | Cost to fix |
|---|---|
| Spec review | One line added to the spec. Minutes. |
| Conformance review | Regenerate, re-verify, re-review. An hour. |
| Production | An incident, a double-charged customer, a postmortem. Days. |

Same defect, three orders of magnitude. The spec review gate is just the cheapest place on that table to stand.

**What the spec reviewer looks for — and what they do not.** A spec reviewer is not reviewing design taste, not choosing between Redis and Memcached (the spec already decided), and not commenting on code that does not exist. They hunt for exactly one thing: **places where the spec is not a complete, unambiguous, testable statement of the agreed intent.** Every gap they find is a place the AI would otherwise guess.

Run this checklist down a feature spec. Ten to fifteen minutes.

| Check | What you are hunting | In the idempotency spec |
|---|---|---|
| Every criterion is testable | A line you cannot turn into a pass/fail test | "Handles retries gracefully" would fail this; criterion 2 passes it |
| No missing cases | Walk the inputs: empty, malformed, concurrent, duplicate, boundary, multi-actor | The in-flight case was missing — it became criterion 4 |
| No contradictions | Two criteria that cannot both hold | None here |
| Interface fully pinned | "Returns an error" with no status code or body shape | Every status code and error body is named — good |
| Constraints rule out the dangerous build | The implementation freedom that becomes a correctness bug | Atomic claim via `SET ... NX` is pinned; without it a check-then-write race ships |
| Non-goals stop gold-plating | Capabilities the AI might "helpfully" add | "Cross-region replication: non-goal" prevents 200 lines nobody wants |
| Open questions are empty | Any unresolved decision | Must be resolved before approval, never deferred to generation |
| Problem matches scope | Spec solves more, or less, than the stated problem | Scope is exactly "POST /payments retries" |

Most rows are a fast yes. The row that earns the whole review is **"no missing cases"** — that is where a careful reviewer mentally executes the feature against ugly inputs and finds the case the author's happy-path brain skipped. The in-flight case is the canonical example: the author thought about "same key again" and "same key, different body," but not "same key again *while the first one is still running*." That one question, asked in spec review, is the gap between a correct feature and a race condition.

**Accountability — people miss this, and it is non-negotiable.** When a spec reviewer approves a spec, they are not rubber-stamping a document. They are taking **co-ownership of the intent.** In the old loop, whoever approved the diff owned the resulting bug. In the spec-driven loop accountability splits cleanly: if the generated code faithfully implements the spec and the behavior is still wrong, that is a **spec defect** — it belongs to the spec author and the spec reviewer, not to the AI and not to the conformance reviewer. Say this out loud on your team. A review gate with no accountability behind it decays into a formality within a month.

**Keep it a pass, not a committee.** Spec review for a feature-sized change is one reviewer, asynchronous, time-boxed — the same shape as a normal code review, just earlier and on a shorter document. It is not a meeting. The failure mode to watch is spec review swelling into a design debate that should have happened when the ticket was scoped, or a bikeshed over wording. If a spec raises genuine architectural questions, that is the signal to escalate it to a real design review — not to relitigate architecture in a comment thread. The routine case stays fast, because the speed of the whole method depends on this gate staying cheap.

A spec that clears this gate is approved, frozen, and ready to generate from. Two stops remain on the map: turning the approved spec into code, and the second review gate — where a human finally does look at the diff, but reads it in a way the old loop never taught them to.

---

## Driving the generation

The spec is approved and frozen. Turning it into code is the one stage with no human in it — and the thing to internalize first is why that is safe: **you do not prompt the AI, you point it at the spec.** The spec file *is* the prompt. There is no wording to craft and no context to assemble by hand; that work already happened in stages 2 and 3 and is sitting in `specs/payments-idempotency.md`. Generation is just "implement this file."

You have three ways to drive it. Pick by how often you do this kind of work, not by which sounds most advanced.

| Mode | What it is | Use when |
|---|---|---|
| Interactive | You open the spec in Claude Code / Cursor and ask it to implement | You are learning the method, or the change is a genuine one-off |
| Agent | A non-interactive agent reads the spec file and edits the repo | The normal case — feature work, multi-file changes |
| Harness | A fixed script that always generates the same shape of artifact | The same spec-shaped job recurs often — clients, migrations |

For the idempotency feature, agent mode is one command:

```bash
claude -p "Implement specs/payments-idempotency.md.
Write the implementation and one test per numbered acceptance criterion.
Build nothing the spec lists as a non-goal." \
  --allowedTools "Edit" "Bash(go test:*)"
```

Notice what is *not* in that command: any detail about idempotency. The status codes, the Redis key shape, the in-flight case — none of it is repeated, because repeating it would create a second, unreviewed copy of the spec. The command points; the spec speaks.

**Generate the tests, not just the code — and from the criteria.** The instruction "one test per numbered acceptance criterion" is doing real work. Each line of the spec's acceptance-criteria section becomes a named test: criterion 4 becomes a test that fires a second request while the first is in flight and asserts a 409. This is what makes the spec *executable*, and it is what the conformance reviewer checks against in the next stage.

There is a trap here worth naming now. If the same AI writes the code and the tests from the same spec in one pass, and it *misread* the spec, the code and the tests come out wrong **together, and consistently** — the tests pass, because they encode the same misreading as the code. The machine gate goes green on a wrong feature. The defense is not to distrust the AI; it is to remember that the **human-written acceptance criteria are the anchor.** Tests are checked against the *spec*, never trusted because they are green. (That is a core job of conformance review, next.)

**Machines check before humans look.** The moment generation produces a diff, the verification gate runs — compile, lint, type-check, the new tests, and the entire existing suite. This is stage 5, fully automated. A red gate never reaches a person; it loops straight back to generation with the failure text attached, and the AI retries under a bounded budget. Humans only ever spend attention on a diff that already builds, lints, and passes every test.

**When it comes back wrong, fix the spec — not the code.** This is the cardinal rule of the method, and the one newcomers break first. A generation can be wrong two ways:

- *It failed the machine gate.* Feed the error back and regenerate, bounded retries. If it cannot pass after a few tries, the spec is probably ambiguous — go up a level.
- *It passed the machine gate but a human sees it is wrong at conformance review.* Either the spec was ambiguous and the AI satisfied it with the wrong behavior, or the AI misread a clear spec.

In **every** case the fix goes into the spec — or, rarely, the generation instructions — and you **regenerate.** You do not hand-edit the generated code. The instant you patch generated code by hand, the code stops matching the spec, the spec stops being the source of truth, and you are quietly back in the old loop with a stale design doc beside it. If the generated code is wrong, the spec failed to prevent it; make the spec prevent it, and let the spec produce correct code. Hand-patching feels faster on a Tuesday afternoon — it is exactly how teams abandon spec-driven development without noticing they have.

A generation that clears the machine gate is now a diff a human can finally review — and review properly. That is the last stop on the map, and the one the old loop never taught you how to do.

---

## The conformance review gate

This is the stage where a human finally opens the diff. After everything about *not* reviewing code line by line, that can feel like a contradiction. It is not. What changed is not *whether* you read the code — it is *what question you answer while you read it.*

Old diff review asked: *"Is this how I would have written it?"* You were checking authorship — style, structure, the choices you would have made. Conformance review asks one different question, and only this one: **"Does this code faithfully implement the spec — and now that real code exists, is the spec still right?"** You are not the author's peer grading their work. You are an auditor checking a translation against its source.

That reframe has teeth. It tells you concretely what to do, and what to stop doing.

**The core technique: map every criterion to code and a test.** Open the spec and the diff side by side and walk the acceptance criteria one at a time. For each, find two things — the code that implements it, and the test that proves it. Criterion 4, in-flight request returns 409, must trace to a code path that detects the in-flight state *and* a test that exercises it. A criterion with code but no test is an unproven claim; a criterion with neither is a hole. Then go the other direction: any hunk in the diff that does *not* trace back to a criterion or a constraint is dead weight or silent scope creep — and if it touches something the spec listed as a non-goal, it is a defect, full stop.

**Read the tests against the spec, not against the code.** This is the highest-skill part of the job and it catches the worst bugs. A green test proves the code does what the test says — not that the test says what the *spec* says. Remember the trap from generation: one AI, one pass, one misreading flows into both the code and its test, and they pass together. So you do not see "criterion 4: PASS" and move on. You read the body of that test. Does it genuinely start a request, hold it mid-flight, fire a second one, and assert 409 — or does it hit the endpoint twice in a tight loop and assert something vaguer that happens to pass? The test must encode the *criterion*. If it encodes the code instead, it is theater, and only a human reading it against the spec will notice.

**Stop nitpicking the style.** The AI named a variable `idemKey` where you would have written `idempotencyKey`; it used a switch where you would have used a map. Let it go. You are reviewing a build output — relitigating its style is as useful as reformatting a compiler's assembly. If the code passes the linter and a future human can read it, the AI's local choices are not your battleground, and every minute on cosmetics is a minute not spent reading test bodies against criteria. If you spot a *class* of style problem worth fixing, fix it once — in the generation instructions or a lint rule — so it never recurs. Never hand-correct it in the diff.

**Never let these slide.** The flip side of dropping nitpicks is being immovable on what matters:

- A criterion with no test, or a test that does not actually exercise it.
- Any behavior not traceable to the spec — especially anything touching a non-goal.
- A constraint quietly ignored. The spec said claim the key with an atomic `SET ... NX`; if the code does a `GET` then a `SET`, that is a race that passes every test on a quiet machine and double-charges under load. Verify the constraint *in the code*, not just the criterion in a test.
- Something the spec did not anticipate but your domain judgment flags. The spec said "store the response body in Redis." Reading the code, you notice the payment response carries the card's last four and a billing address — now sitting in Redis, unencrypted, for 24 hours. The spec never considered it. That is not a reason to approve; it is a reason to send it back to **stage 2**. The spec is precise, but it is not omniscient, and the conformance reviewer is the last human who can catch what it failed to imagine.

**Use AI to do the mechanical pass.** The criterion-to-code-to-test mapping is tedious, and an AI is good at it. Before you review, have one produce the map: *"list every acceptance criterion in this spec; for each, point to the implementing code and the test; flag any diff hunk not traceable to the spec."* That hands you a structured starting point in seconds. But it is a starting point — the AI cannot be the only reviewer, because it shares the original misreading risk. AI does the mapping; the human does the judgment and carries the accountability.

**Accountability.** It pairs exactly with spec review. The spec reviewer owns spec defects; the **conformance reviewer owns fidelity defects** — approve a diff that does not match the spec, and the resulting bug is theirs. Together the two gates leave no defect unowned: wrong intent belongs to spec review, wrong translation belongs to conformance review, and "the AI did it" is never an answer.

The gate as a checklist:

| Check | Pass looks like | In the idempotency diff |
|---|---|---|
| Every criterion has implementing code | A code path per criterion | All 8 criteria map to code |
| Every criterion has a real test | Test exercises the criterion, not a weaker proxy | The in-flight test genuinely holds request 1 mid-flight |
| Tests read against the spec | Test body encodes the criterion's wording | Criterion 4's test asserts 409, not just "an error" |
| Every constraint honored | Constraint visible in the code | Key claimed with `SET ... NX`; key shape `idem:{account}:{key}` |
| Nothing untraceable | No hunk without a spec line behind it | No cross-region code — it is a non-goal |
| Domain judgment applied | Reviewer flags what the spec missed | PII-in-Redis question raised, sent back to stage 2 |

Clear that checklist and the diff is approved. Spec, code, and tests merge as one unit — stage 7 — and the loop is complete. You have now seen all seven stops. What remains is to step back from the single feature and look at what this does to a whole *team*: the new review process as an operating model, not just a sequence of gates.

---

## The new review process

Up to now, review has been two gates inside one feature's journey. Step back to the team. Your org has a *review process* — CODEOWNERS files, required approvals, PR templates, the unwritten norms about who looks at what and how fast. Spec-driven development rewrites that process, and "we added a spec review" badly undersells the change.

The headline: **your PRs still need two approvals, but they are now two *different* approvals.** In the old process, "two approvals" meant two engineers each formed an opinion about the same diff — redundant by design, two sets of eyes on one artifact. In the new process the two approvals are not redundant. They are a **spec approval** and a **conformance approval**: two gates, on two artifacts, needing two skills, carrying two kinds of accountability.

| | Old review process | Spec-driven review process |
|---|---|---|
| Artifact reviewed | The diff (twice) | The spec, then the code's conformance to it |
| The two approvals | Redundant — two eyes, one diff | Distinct — intent gate, then fidelity gate |
| First reviewer asks | "Is this code good?" | "Is this spec complete, unambiguous, testable?" |
| Second reviewer asks | "Is this code good?" | "Does the code match the spec?" |
| Owns a wrong feature | Whoever approved the diff | Spec author + spec reviewer |
| Owns code that misbuilds the spec | Whoever approved the diff | Conformance reviewer |

**Who staffs each gate.** The two gates want different people. Spec review is the senior-leaning one — closer to design review than code review; it needs domain context, product sense, and the particular skill of mentally executing a feature against ugly inputs to find missing cases. Domain owners and senior or staff engineers belong here. Conformance review is rigorous but more mechanical: traceability, careful test-reading, the checklist from the last beat, with a domain-judgment backstop. A mid-level engineer does it well. And the two reviewers should be **different people** — not as bureaucracy, but because the spec reviewer has already internalized the spec's framing and shares its blind spots; a fresh person at conformance is a genuinely independent check. On a team too small for that, at least make one person review the spec and the conformance in two separate sittings.

**The PR mechanics.** Make the process enforce itself, the way you would any invariant. Two concrete changes:

- **CODEOWNERS gains the spec.** The `specs/` directory gets its own owners — the domain owners — distinct from the code owners. Editing a spec now requires a spec owner's approval, by infrastructure, not etiquette.
- **The PR becomes two-phase.** The cleanest pattern: the spec is committed and reviewed *first* — its own small PR, or the opening commit — with spec review done before generation is allowed to run. Then the generated code and tests are pushed onto the change, and conformance review runs on the full diff. Branch protection requires both a `specs/` owner approval and a code owner approval. The gates are now structural, not cultural.

**What changes around the gates.** Three knock-on effects to say out loud to your team:

- **Estimation moves.** You no longer estimate typing — typing is nearly free. You estimate the spec and the review rounds. A feature's cost is "how ambiguous is the intent" plus "how many regenerate loops," not "how many lines." Vague features are expensive; that was always true, but now the cost is visible up front instead of buried in debugging.
- **"Done" moves.** Done is no longer "the code works." Done is: spec merged, code conformant, tests green, and the spec accurately describes what shipped. A feature whose code works but whose spec lies is not done — it is a documentation bug waiting to mislead the next engineer.
- **Review must be fast, or the method dies.** Spec review blocks generation; a spec sitting unreviewed for two days stalls the whole feature. Put a real SLA on it — same-day for feature-sized specs. The throughput win of spec-driven development is entirely cancelled by slow gates. If review is your bottleneck, the AI's speed bought you nothing.

**The seniority rebalance — do not skip this.** The old apprenticeship was "juniors write a lot of code and learn the codebase by writing it." Generation removes that path. The new ladder: put junior engineers on **conformance review** first — auditing generated code against a spec is one of the fastest ways to learn a codebase, and the checklist gives them a concrete frame. They graduate to **spec authoring**, then to **spec review**, which is now the senior skill of the discipline. If you do not consciously redesign the ladder, you get a generation of engineers who can prompt but cannot specify — and specifying is the job.

**Watch these numbers.** A process you cannot measure decays.

| Metric | Healthy signal |
|---|---|
| Spec-review turnaround | Within SLA — usually same-day |
| Regenerate loops per feature | Low and stable; a rising trend means specs are getting vaguer |
| Defect source split | Bugs traced to spec gaps vs conformance misses — tells you which gate to strengthen |
| Production escape rate | Flat or falling as code volume rises — the whole point |

If escapes climb while you ship more code, one of the two gates is rubber-stamping. The defect-source split tells you which one.

That is the review process as an operating model. The method is now complete end to end — reframe, map, spec, two gates, generation, merge, and the team process around them. What is left is the honest part: how to adopt this without it collapsing in the first month, and where spec-driven development is the wrong tool.

---

## Getting started and pitfalls

You have the whole method now. The last questions are how to get it running on a real team without it falling apart in the first month — and where not to use it at all.

**Do not big-bang it.** A team-wide mandate on Monday — new CODEOWNERS, new PR rules, "all features are spec-driven now" — fails, because nobody has the muscle memory and every rough edge becomes an argument. Roll it in.

- *Week one:* one engineer, one real feature — spec-shaped, not on the critical path, not trivial. Write the spec by hand, run a real spec review with a domain reviewer, generate, run a real conformance review. Feel every stage once.
- *Weeks two to four:* three to five more features the same way, still with zero process change. You are building judgment — what a tight spec feels like, how long review takes — and collecting your own examples.
- *Then formalize:* create `specs/`, add CODEOWNERS, turn on branch protection for the two gates, set the review SLA. Process comes last, after the team already knows the shape of the work.
- *Train in the right order:* teach conformance review first — a concrete, checklist-driven skill anyone can pick up. Then spec authoring. Then spec review. That is also the seniority ladder from the last beat.

**The failure modes that kill it.** Every one of these is a quiet drift, not a loud break — which is exactly what makes them dangerous. Watch for them by name.

| Failure mode | What it looks like | The fix |
|---|---|---|
| Hand-patching | Engineers editing generated files directly to "just fix it" | The cardinal rule: fix the spec, regenerate. Make it a review-blocking offense. |
| Spec theater | Specs that are reworded tickets — "should handle errors gracefully" | Enforce the quality bar in spec review: every criterion is a test, or it is not done. |
| Slow review | Specs sitting unreviewed for days | A real SLA and a wide enough reviewer pool. Slow gates erase the whole gain. |
| Rubber-stamp conformance | Thirty-second approvals; escape rate climbing | The checklist, the AI-assisted mapping, and named accountability for fidelity defects. |
| Over-specification | Specs pinning variable names and file layout | Pin only what affects correctness. A spec is not pseudo-code. |
| Throwaway specs | Spec written after the code, or never updated | Enforce spec-first ordering; the spec is a merged artifact, not a draft. |

**Where spec-driven development is the wrong tool.** It is a method, not a religion. Reach for something else when:

- **The change is tiny.** A one-line fix, a config bump, a typo. The spec would cost more than the change. Just make it.
- **The work is genuinely exploratory.** A spike, a prototype, "I do not know what I want yet." You cannot specify what you have not discovered. Explore interactively *first*, then write the spec for the thing you decided to keep.
- **Correctness cannot be written down.** UI feel, visual polish, a performance tune that is measure-and-tweak. You can spec the measurable parts; you cannot spec taste. Spec what you can, do the rest by hand.
- **It is an emergency.** A 3 a.m. sev1 hotfix. Fix it now, write the spec into the postmortem. Never let process block incident response.

The honest summary: spec-driven development shines exactly when **intent is knowable in advance** and **correctness is expressible.** Most production feature work clears that bar. When a task does not, do not force it — use the method where it pays, and use your hands where it does not.

One thread is still loose. Every feature in this tutorial ended at "merge" — but the spec does not stop existing at merge, and what happens to it afterward decides whether spec-driven development survives its second year. That is the final beat.

---

## Specs after merge

Every feature in this tutorial ended at stage 7, "merge." Look at what merged: the spec, the code, and the tests, together. The code and tests are the parts that run in production. The spec is the part that *lasts* — and treating it as a permanent asset, not a one-time input, is what separates a team that does spec-driven development for one quarter from a team that does it for years.

**The spec is your best documentation — because it cannot rot quietly.** A wiki page drifts from reality the day after it is written and nobody notices. A spec is different: it lives in `specs/`, in the repo, beside the code, and it is the literal source the code was built from. It states intent, acceptance criteria, constraints, and — uniquely — non-goals and the *why*. The next engineer who has to touch idempotency does not reverse-engineer it from the code; they read `specs/payments-idempotency.md` and know, in two screens, exactly what the feature must and must not do. That is documentation that was true by construction.

**You change a feature by changing its spec.** Requirements move — say the idempotency window goes from 24 hours to 7 days. You do not open the code. You open the spec, change the TTL in the constraints and criterion 8, and send it through the exact same loop: spec review, generate, verify, conformance review, merge. The code change falls *out* of the spec change. This is the cardinal rule extended across time — the spec is always edited first, the code always follows — and it means a feature's entire history is the version history of its spec.

**Drift is the long-term enemy.** Spec-driven development dies slowly when the spec and the code stop agreeing. It happens two ways: someone hand-edits the code (the cardinal sin), or someone edits the spec without regenerating. Either way the spec quietly becomes a lie — and a spec you cannot trust is worse than no spec, because people still believe it.

The instinct is to catch drift by regenerating from the spec and byte-diffing against the committed code. **That does not work** — generation is not deterministic, so a faithful regeneration differs in a hundred harmless ways and the diff is all noise. You need real mechanisms instead.

**What actually keeps spec and code together:**

- **Make generated code obviously generated.** A header — `// GENERATED FROM specs/payments-idempotency.md — edit the spec, not this file.` — and, ideally, a dedicated location. Nobody hand-patches a file that announces it is a build output.
- **The tests are the bridge.** The spec's acceptance criteria became named tests; those tests are the executable contract between spec and code. As long as every criterion has a faithful test and the suite is green, the code conforms to the spec. Drift shows up as a criterion with no test, or a test that no longer matches its criterion — exactly what conformance review checks. Drift detection is not a new tool; it is conformance review, run again.
- **Enforce co-change in CI.** A commit that touches generated code must also touch its spec; a commit that touches a spec must regenerate. A simple CI rule — flag a generated file changed without its spec, or a spec changed without its tests — turns drift from silent rot into a red build.
- **Audit on a schedule.** Periodically run the AI conformance map from stage 6 as a job: every criterion, its code, its test, anything untraceable. It is cheap, and it surfaces drift that slipped through.

**Where this leaves you.** Go back to the first beat — *stop authoring code.* Now you can see the whole shape of what that meant. The code in your repository is no longer the thing you build and protect; it is a build output, regenerable from its source. The thing you actually build, review, own, and accumulate is a **library of specs** — precise, version-controlled statements of what every feature does and why. That library is the asset that compounds: it documents the system, it drives the AI, it onboards the next engineer, and it outlives every model upgrade and every rewrite. The code was always going to change. The spec is what you were really authoring all along.
