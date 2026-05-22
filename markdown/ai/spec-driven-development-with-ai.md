# Spec-Driven Development with AI

*Integrating AI code generation into a production codebase — honestly. The "spec" is not a document.*

---

## "Spec-driven" does not mean writing specs

There is a popular version of this idea where every feature gets a markdown spec file: intent, acceptance criteria, constraints, non-goals. It reads well in a blog post. In a real codebase it is a liability — a prose file that duplicates the code, is enforced by nothing, and rots the moment someone changes the code without changing it. You end up with two sources of truth and no way to tell which one is lying. Often the prose is harder to read than the code it describes.

The honest version is narrower, and older. **A spec is a machine-checkable contract that the AI generates against and that CI fails on.** If a tool cannot mechanically check the code against it, it is documentation — and documentation does not make code generation reliable.

You already have three things that clear that bar. Not one of them is a new file.

## The three specs you already have

**1. Schemas.** OpenAPI, protobuf, SQL DDL, GraphQL SDL. This is the real, boring, decade-old spec-driven development: a schema goes in, a deterministic generator produces typed clients, models, and stubs, and the output is stamped `// Code generated — DO NOT EDIT`. Nobody reviews the generated file because nobody hand-edits it. If your codegen problem is schema-shaped, use a schema and a real generator — an LLM is the wrong tool for that job.

**2. Types.** A function signature is a spec the compiler enforces. `func ProratedCharge(monthlyCents, daysUsed, daysInCycle int) (int, error)` already tells the AI — and the compiler — the exact shape of the answer. The tighter your types, the smaller the space of wrong code the AI can produce. Types are a spec you get for free, and one that can never drift: if the code violates it, the code does not compile.

**3. Tests.** This is the spec for *behavior*. A test is executable acceptance criteria — an input, an action, an expected result — and CI fails if the code disagrees. It sits next to the code, it runs on every commit, and unlike a prose spec it cannot quietly rot, because a stale test is a red build.

That is the whole toolkit. The rest of this note is how to use it with AI, and the one change that actually matters: review.

## The workflow — it is TDD with a generator

Here is the real loop, with no new artifact in it. Idempotency for `POST /payments`: a client sends an `Idempotency-Key` header, and a key it has used before returns the original result instead of charging twice.

**Step 1 — write the spec as a test file.** The behavior you want *is* the test:

```go
// payments_idempotency_test.go
func TestIdempotency(t *testing.T) {
	srv := newTestServer(t) // handler wired to a fake Redis + charge store

	// Same key + same body -> one charge, replayed response.
	key := "abc-123"
	first := srv.post(t, body{Amount: 3000}, withKey(key))
	requireStatus(t, first, 201)

	second := srv.post(t, body{Amount: 3000}, withKey(key))
	requireStatus(t, second, 201)
	requireHeader(t, second, "Idempotency-Replayed", "true")
	requireChargeCount(t, srv, 1) // the spec, enforced

	// Same key + different body -> 422, still one charge.
	conflict := srv.post(t, body{Amount: 9999}, withKey(key))
	requireStatus(t, conflict, 422)
	requireChargeCount(t, srv, 1)

	// No key -> behaves exactly as before, no idempotency path taken.
	plain := srv.post(t, body{Amount: 3000}) // no key
	requireStatus(t, plain, 201)
}
```

Everything a markdown spec would have stated is here — the replay case, the body-mismatch case, the no-key non-goal — except these *run*. `requireChargeCount(t, srv, 1)` is the acceptance criterion, in a form CI can fail on.

**Step 2 — generate the implementation.** Point the AI at the failing tests: *"make `payments_idempotency_test.go` pass, change nothing else."* The tests are the prompt.

**Step 3 — CI gates it.** Compile, type-check, lint, the new tests, and the entire existing suite. Deterministic, machine-checked, fail-closed. A red gate goes back to generation; it never reaches a human.

**Step 4 — review.** Covered below — this is the part that genuinely changes.

**Step 5 — merge.** Code and tests, together. No spec document, because the tests are the spec.

If you cannot write the test first, that is not a reason to write prose instead — it is a sign you do not yet understand the behavior, and no markdown file will fix that. Figure out the behavior, then it is a test.

## When a prose doc is actually worth it

Sometimes types and tests genuinely cannot carry the intent. Then — and only then — write prose:

- A large or cross-cutting feature where a reader needs the map before the diffs.
- The non-obvious *why* behind a decision: "we chose Redis over the primary DB because of write-amplification under retry storms."
- A contract that several teams build against before any code exists.

That is a **design doc**, and you already write those when the work warrants it. The rules keep it from becoming litter: one per epic, never one per feature; it explains intent to *humans* and does not drive generation; and the moment a decision in it becomes testable, it moves into a test and leaves the doc. A design doc is for what tests cannot express, and nothing else.

If you are reaching for a doc on a small feature, that is the signal you have over-applied the idea. The fix for a small feature is a good test, not a paragraph.

## What actually changes about review

This is the genuinely new part, and it costs zero new files.

When a human typed the code, review asked *"is this how I would have written it?"* When an AI generated it, that question is mostly noise — you are critiquing the style of a build output. Review has to shift to two questions that matter:

- **Does it do the right thing?** Read the behavior, not the syntax.
- **Is that behavior pinned by a test?** Every behavior in the diff should have a test that fails if it breaks.

Concretely, for an AI-generated diff:

- **Stop reviewing style.** It passed the linter and the names are fine. Relitigating a build output's style is wasted review.
- **Review test coverage hard.** The dangerous AI failure is not ugly code — it is a plausible behavior with no test, or a test that asserts nothing. Read the test bodies. Confirm each one would actually fail if the code were wrong.
- **Check scope.** AI gold-plates. Anything in the diff not tied to the task is suspect; cut it.
- **Use the AI on itself.** *"List every behavior in this diff and the test that covers it; flag any behavior with no test."* It is good at that mechanical pass. You make the judgment call — it does not get to be the only reviewer.

The crisp version: in old review you defended the codebase one diff at a time, with your eyes. In AI review you defend it by making sure **every behavior is tested** — because the test suite, not your memory of today's diff, is what holds the line on the *next* AI change to that code.

## The honest bottom line

| Practice | Verdict |
|---|---|
| Schema-driven generation (OpenAPI, protobuf, SQL) | Real, old, deterministic. Use it where the problem is schema-shaped. |
| Tests + types as the spec, CI as the gate | Real. The practical core of trustworthy AI codegen — mostly TDD held to honestly. |
| The review shift (behavior + coverage, not style) | Real, file-free, and the most underrated change. |
| A markdown spec file per feature | Mostly not how production teams work. It rots, it duplicates, it is harder to read than the code. Skip it. |
| Prose design docs | Worth it per epic, for intent tests cannot express. Not a per-feature tax. |

You do not litter the repo. The spec was already in your codebase — it is the tests and the types. AI code generation does not add a new artifact to maintain; it just raises the cost of having weak tests and loose types, and shifts your review effort from style to coverage.
