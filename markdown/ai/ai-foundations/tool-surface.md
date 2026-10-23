# Tool Surface

> Foundation `AI-F3`. Depends on the spine (`ai-for-the-systems-engineer.md`, Row 3). Picks up the third row of the translation map — the one where the model becomes the caller of an RPC you used to dispatch yourself.

## You Shipped Prose Into Production

Two tool definitions, side by side. Both pass schema review. Both ship.

**Version A:**

```json
{
  "name": "delete_user",
  "description": "Deactivate a user account.",
  "parameters": {
    "type": "object",
    "properties": {
      "user_id": { "type": "string" }
    },
    "required": ["user_id"]
  }
}
```

**Version B:**

```json
{
  "name": "delete_user",
  "description":
    "Permanently deactivate a user account. This action is irreversible
     and will revoke all sessions, hide all user data from search, and
     notify the user by email. Call ONLY when the human has explicitly
     named the account by its email or user_id and confirmed they
     understand the action is permanent. Do NOT call to 'clean up',
     'archive', or 'tidy' old accounts — for those, use propose_archive
     instead.",
  "parameters": {
    "type": "object",
    "properties": {
      "user_id": {
        "type": "string",
        "description": "The exact user_id the human named in this turn. Must not be inferred from session context."
      }
    },
    "required": ["user_id"]
  }
}
```

Now run the same user message through each: *"can you clean up my old account from years ago?"*

```
              user message
                   │
        ┌──────────┴──────────┐
        ▼                     ▼
   ┌─────────┐           ┌─────────┐
   │ Surface │           │ Surface │
   │   A     │           │   B     │
   └────┬────┘           └────┬────┘
        │                     │
   model picks:          model picks:
   delete_user           propose_archive
   user_id = session     (refuses delete_user;
   user's current id      explains why; asks
        │                 for explicit email)
        ▼                     │
   ✗  ACCOUNT GONE            ▼
                          ✓  user clarifies
                              before any
                              destructive call
```

The wire shape did not change. The schema did not change. The handler behind `delete_user` is the same Go function in the same binary. **The string the model read changed**, and the system behaved differently — for every user, on every call, in production.

This is the part classical engineers misread the first time. In an old-world RPC, the description string is documentation. A human reads it during integration and never again at runtime. The compiler does not care what it says; the load balancer does not parse it; the handler ignores it. In a tool call, **the description string is the code-path selector, evaluated on every call.** It runs more often than your hot loop. You shipped prose into production, and prose now carries a weight your build system cannot verify.

The doc's job from here: tour each load-bearing prose artifact in the tool surface and show the discipline each one demands. Four artifacts ahead — the name the model routes on, the description it ratifies on, the schema it fills in, and the *shape of the surface itself.* Before any of those, one beat to nail down exactly what flipped, because the inversion is the whole reason the prose matters.

## The Wire Is Familiar. The Caller Is Not.

Look at a classical RPC dispatch:

```
   your code                  your code                remote service
      │                          │                          │
      │ decide TO call           │                          │
      │ compute args             │                          │
      │ emit JSON ──────────────────────────────────────────▶
      │                          │                          │ execute
      │                          │                          │ emit JSON
      ◀ ────────────────────────────────────────────────────│
      │ parse response           │                          │
      │ continue logic           │                          │
```

Now a tool-call dispatch:

```
    model                   your harness               your tool impl
      │                          │                          │
      │ decide TO call           │                          │
      │ pick args                │                          │
      │ emit JSON ───────────────▶                          │
      │                          │ dispatch to handler      │
      │                          │ ─────────────────────────▶
      │                          │                          │ execute
      │                          │                          │ emit JSON
      │                          ◀ ─────────────────────────│
      ◀ ─────────────────────────│                          │
      │ parse response           │                          │
      │ decide what NEXT         │                          │
```

The JSON on the wire is byte-for-byte the shape you have shipped a hundred times. The dispatcher you write is unchanged — same routing, same handler signatures, same error pathways. The tool implementation behind it is, in most production systems, the *same service code you already had.*

**One bit flipped: the box at the top of the diagram.**

In the classical version that box is your code, reasoning over types you defined, with a stack trace you can walk. In the tool-call version that box is a model, reasoning over a description string you wrote on a Friday afternoon, with no stack trace at all. Your old code called `payments.charge()` because a specific branch executed. The model calls `payments.charge()` because the tool's name, description, and surrounding peers made it the highest-probability action *for the message it just read.*

A useful frame: a classical RPC client is **deterministic; debuggable; breakpoint-able.** A model client is **probabilistic; opaque; observable only after the fact.** Every classical reflex applies on the wire and below — auth, idempotency, retries, circuit breakers, schemas. Every classical reflex *fails* above the wire — there is no breakpoint inside the model, no way to step into the decision, no way to assert *"if the user says X, call Y."* All you can do is shape the inputs the model reads at decision time, and measure what comes out.

The four load-bearing prose artifacts the model reads at decision time, in the order it reads them:

```
   ┌────────────────────────────────────────────────────────────┐
   │  The Tool Surface (what the model sees on every call)      │
   ├────────────────────────────────────────────────────────────┤
   │   1. TOOL NAMES        ← the routing table entries         │
   │   2. TOOL DESCRIPTIONS ← the contract per entry            │
   │   3. ARG SCHEMAS       ← the shape of each call            │
   │   4. SURFACE SHAPE     ← which tools exist at all          │
   └────────────────────────────────────────────────────────────┘
        │              │              │              │
        ▼              ▼              ▼              ▼
     beat 3         beat 4         beat 5         beat 6
```

Each of the next four beats is one artifact, in the order the model encounters it.

## Tool Names Are A Routing Table The Model Reads

The model's view of your service is a flat list of `(name, description)` pairs plus arg schemas. **The name is what it scans first.** Get the name wrong and no amount of description prose recovers — the model is biased toward the name before it reads anything else.

In classical RPC, function names are labels for humans. Rename `delete_user` to `kill_user` and the compiler does not care; the wire identifier might be a hash. In a tool call **the name is a load-bearing string the model uses to route.**

Three names, same underlying function, same user message:

```
   "remove this user"  ──────┐
                             │
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
   delete_user        deactivate_account    archive_user_record
        │                    │                    │
        │                    │                    │
   model selects:      model selects:        model selects:
   very high prob.     moderate prob.        low prob.
   (verb "delete"      (semantic synonym     (model needs the
    matches user's     of "remove", not       user to explicitly
    word "remove")     a lexical match)       say "archive")
```

Same function. Three different invocation rates. Three different failure profiles. The name is policy, not aesthetics.

Two failure patterns I have lived through enough times to call rules:

### Name collisions are nondeterministic selection

Two tools whose names *or descriptions* overlap semantically — `get_user` and `lookup_account`, `send_message` and `notify_user`, `fetch_invoice` and `read_invoice` — produce selection that flips based on phrasings of the user message you do not control.

```
   user message: "tell them about the outage"
                              │
        ┌─────────────────────┴─────────────────────┐
        ▼                                           ▼
   send_message(channel, body)               notify_user(user_id, body)
        │                                           │
        │   model picks one of these                │
        │   based on subtle prose framing.          │
        │   You will not know which until prod.     │
        ▼                                           ▼
   ✓ correct half the time                  ✓ correct the other half
   ✗ wrong the other half                   ✗ wrong the other half
```

Symptom in the field: an integration test that worked yesterday flakes today; the only diff is that someone tweaked one of the two descriptions. **The fix is not more prose.** The fix is to *merge or remove.* One tool, one purpose, one name. If two functions exist because two teams own them, merge the surfaces or pick one for the model and let the other stay internal.

### Verb-noun discipline navigates in straight lines

Names of the form `<verb>_<resource>` (`fetch_invoice`, `cancel_subscription`, `propose_refund`) route cleanly. Names that mix conventions (`getUserInfo`, `account_lookup_v2`, `do_the_thing`) make selection fuzzier — and "fuzzier" here is a measurable accuracy regression on a labeled set, not a vibe.

Prefer **active verbs that match what the action does**, not what it returns. `fetch_invoice`, not `invoice` (a noun reads as a resource, not an action). `propose_refund`, not `refund_request_create` (the model has to parse the latter; it reads the former cold). The model does roughly what your most disciplined ex-colleague would have done reading the name without context — and that ex-colleague did not work in your codebase.

> **The staff-level question** is not *"what is the cleanest name?"* It is *"what name uniquely routes the message I expect this tool to handle, and fails to route every other message?"*

The next prose artifact is the description — the second thing the model reads, and the artifact that does almost all the heavy lifting on a well-designed surface.

## The Description Is The Contract The Model Sees

If the name pulls the model toward the tool, the description ratifies the route. Most teams ship a one-sentence description (*"Deactivate a user account."*) and call it done. The model is then making routing decisions on a one-sentence contract for an action that might delete real customer data.

The descriptions that hold up in production have a fixed anatomy:

```
   ┌─────────────────────────────────────────────────────────────────┐
   │ Tool description anatomy — five sections, in this order         │
   ├─────────────────────────────────────────────────────────────────┤
   │  1. ONE-LINE PURPOSE     What does this do, in one verb-led     │
   │                          sentence.                              │
   │                                                                 │
   │  2. WHEN TO CALL         The conditions on the user's message   │
   │                          that should trigger this tool.         │
   │                                                                 │
   │  3. WHEN NOT TO CALL     The conditions that look like a match  │
   │                          but are not. Name the peer tools they  │
   │                          map to instead.                        │
   │                                                                 │
   │  4. SIDE EFFECTS         What gets mutated, what is permanent,  │
   │                          what notifications fire, what is       │
   │                          reversible and what is not.            │
   │                                                                 │
   │  5. ARG SEMANTICS        For each argument, what the value must │
   │                          MEAN (not just its type) and where in  │
   │                          the conversation it should come from.  │
   └─────────────────────────────────────────────────────────────────┘
```

Section 3 — *when NOT to call* — is the section nine teams out of ten skip, and it is the section that prevents most failures. The model has nothing else to disambiguate `delete_user` from `archive_user`; it picks by name similarity and prior. Telling it explicitly *"do NOT use this for archive — use propose_archive instead"* moves it from a probabilistic pick to a near-deterministic one for the queries that fall in the gap.

The same `delete_user` from beat 1, written to the anatomy:

```
delete_user
│
├─ PURPOSE      Permanently deactivate a user account.
│
├─ WHEN TO      The human has explicitly named the target account by
│  CALL         email or user_id AND has confirmed in this turn that
│               the action is permanent.
│
├─ WHEN NOT     The request uses words like "clean up", "archive",
│  TO CALL      "remove old", or "tidy" — those are not deletions.
│               Use propose_archive(user_id) instead.
│               The user named the account only by relation ("my old
│               one", "the test account") without an identifier.
│
├─ SIDE         Revokes all active sessions; hides user data from
│  EFFECTS      search; sends a confirmation email. Irreversible after
│               24 hours; recoverable by support within 24 hours via
│               a separate tool.
│
└─ ARG          user_id is the exact identifier the human named in
   SEMANTICS    THIS turn. Do not infer from session context. Do not
                derive from the calling user's session.
```

That description is roughly 130 words; about 175 input tokens. At one million calls per day on a surface that always includes it, that is 175M tokens of "tool description" per day — call it $87.50 a day on a mid-tier model at $0.50 per million input tokens. Compare to the all-in cost of one wrong `delete_user` call in production (postmortem time + refund + trust hit + the call with the customer's lawyer), and the math is not subtle. **Description prose is the cheapest correctness lever on the surface.** Use it.

Two practical disciplines fall out:

### Treat the description as code, not docs

Review it. Version it. Diff it. The description above lives in the same module as the handler — never in a separate `tool-docs.md` that drifts out of sync. When the handler's behavior changes, the description changes in the same PR or the merge is rejected. The same teams that have strict review for SQL migrations let tool descriptions ship with a thumbs-up emoji. The blast radius of a bad description is larger than most migrations.

### Eval the description as a unit

The full discipline lives in `AI-F5`, but the anchor is here: keep a labeled set of queries where you know which tool is correct (and, just as importantly, which tool should not be called), and re-run it whenever a description changes. The classical analog is an integration test for an API; the prose change is the API change.

One closing observation. Notice what the description above does *not* do: it does not specify the tool's *implementation* — no algorithmic detail, no SQL, no service hops. The implementation lives in code. The description is the model's contract for **invocation**, not for execution. Mixing the two produces 400-word descriptions that hurt selection accuracy by diluting the signal (longer ≠ better — the model is reading at the *token-attention* level, and noise drowns signal). Write to the model's decision, not to the engineer reading the file.

The next beat is the third prose artifact — the argument schema. Schemas feel like the part where classical engineering reasserts itself, because schemas are deterministic. They are not — at least not in the part that matters.

## The Schema Constrains. The Harness Enforces.

JSON schema does one job well: it makes some arguments impossible. A schema with `"type": "integer", "minimum": 0` forbids strings and negatives. A schema with `"enum": ["pending", "approved", "rejected"]` forbids anything else. **Schema validation is a wall around the structurally invalid.**

It is not a wall around the semantically wrong.

The `delete_user` failure from beat 1 was schema-valid. The argument was a string. It matched `^u_[a-zA-Z0-9]+$`. It was a real, live `user_id` in the database. The schema had nothing to say about whether it was the *right* live `user_id` — and that is precisely the question the system needed answered before executing.

The validation stack you actually need has three layers. Most teams build only the first.

```
   ┌──────────────────────────────────────────────────────────────┐
   │   model emits tool call                                      │
   │     { "name": "delete_user", "args": { "user_id": "u_42" } } │
   └────────────────────────────────┬─────────────────────────────┘
                                    │
                                    ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ LAYER 1 — STRUCTURAL VALIDATION                              │
   │ Is the JSON well-formed? Does it match the declared schema?  │
   │ Standard JSON-schema validator. Trivial. Free.               │
   │ Catches: type errors, missing required fields, enum misses,  │
   │ pattern violations, range violations.                        │
   └────────────────────────────────┬─────────────────────────────┘
                                    │ pass
                                    ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ LAYER 2 — SEMANTIC VALIDATION                                │
   │ Does the value mean what the schema implied it should mean?  │
   │ Does u_42 exist? Is it owned by the session's principal? Is  │
   │ the principal authorized to delete it? This is the same      │
   │ auth/ACL code you would run on any HTTP endpoint.            │
   └────────────────────────────────┬─────────────────────────────┘
                                    │ pass
                                    ▼
   ┌──────────────────────────────────────────────────────────────┐
   │ LAYER 3 — INTENT VALIDATION                                  │
   │ Did the HUMAN actually ask for this specific action on this  │
   │ specific resource in this turn? Or is the model inferring?   │
   │ For destructive tools, fail closed unless an identifier from │
   │ the user's most recent message resolves to the target.       │
   │ THIS is the layer that prevents the 11:47 AM failure.        │
   └────────────────────────────────┬─────────────────────────────┘
                                    │ pass
                                    ▼
                            dispatch to handler
```

Layer 1 comes free from any JSON-schema library. Layer 2 is your existing auth code; a useful frame is *"every tool call is an unauthenticated HTTP request until the harness proves otherwise."* The model is not an authenticated principal — the session under which the harness runs is. The model is the client; treat its calls with the suspicion you treat a public API.

Layer 3 is the new layer, and most teams discover it the hard way. The check is simple in shape: scan the user's most recent message for an identifier (email, `user_id`, ticket number) that resolves to the target of the call. If no such identifier is present *in the human's own words,* the model is inferring the target — and for destructive tools, inference is not enough.

Two design moves push the schema itself toward catching more semantically:

### Narrow types until ambiguity is structural

Replace `string` with enums or pattern-constrained strings wherever the value space is finite or formatted. `"status": {"type": "string"}` permits anything. `"status": {"enum": ["pending", "approved", "rejected"]}` permits three things. The model is dramatically better at picking from an enum than at free-generating a string that happens to validate against a regex — and any value the schema rejects is a value the harness never has to think about.

```
   loose schema                            narrow schema
   "type": "string"                        "enum": ["read", "write", "admin"]

   ┌───────────────────────┐               ┌─────────┬─────────┬─────────┐
   │  ANY string accepted  │               │  read   │  write  │  admin  │
   │                       │               └─────────┴─────────┴─────────┘
   │  "readonly", "rw",    │               (everything else: invalid at
   │  "writer", "ROOT",    │                layer 1, never reaches the
   │  "admin", "Admin",    │                handler)
   │  "delete_everything"  │
   └───────────────────────┘
   model picks ~10 forms
   you have to handle each
```

### Make ambiguity an argument

If a tool can plausibly be called on the wrong target, add a `confirmation_phrase` argument that the human must have typed verbatim. The harness checks the phrase against the user's last message. The model cannot fabricate the phrase, because the phrase's value space is not in the schema — it is in the *conversation.* Fail closed if the phrase is missing or does not match.

```json
{
  "name": "delete_user",
  "parameters": {
    "type": "object",
    "properties": {
      "user_id": {
        "type": "string",
        "pattern": "^u_[a-zA-Z0-9]+$"
      },
      "confirmation_phrase": {
        "type": "string",
        "description": "Must be the exact phrase the human typed to confirm the deletion. Pulled verbatim from the human's most recent message. Do not paraphrase. Do not fabricate."
      }
    },
    "required": ["user_id", "confirmation_phrase"]
  }
}
```

This is — recognizably — the same pattern as a double-confirm in a destructive CLI (`rm -rf --no-preserve-root`). The novelty is that the second confirmation is checked by your harness, not by the model. The model can fill the field; the harness decides whether to trust the value by grepping the user's last message for it.

> **The schema constrains the shape of the call. The harness enforces the meaning of the call.** A schema alone is theater on destructive tools.

The next beat zooms out from individual tools to the shape of the surface itself — how many tools, in what order, exposed to which conversations. The surface is a design decision, and it is not free.

## The Surface Is Not Free

Every tool definition the model sees costs **input tokens, on every call.** A well-written definition — name, full description, schema with per-field prose — runs 150 to 300 tokens. Thirty tools is 4,500 to 9,000 tokens of *just the tool surface* before the system prompt, before any retrieved chunks, before the user's message.

Connect this to `AI-F1`. The tool surface occupies slot 2 of the six-slot buffer:

```
   The buffer, from AI-F1, with slot 2 sized to a real surface:

   ┌─────┬─────────────────┬─────────────┬─────────┬────────┬──────┬─────┐
   │ sys │   tool surface  │ RAG chunks  │ history │ user   │ out  │     │
   │ 500 │   6,000         │ 4,000       │ 8,000   │ 200    │ 4,000│     │
   └─────┴─────────────────┴─────────────┴─────────┴────────┴──────┴─────┘
            ▲
            │
   Sent IDENTICALLY on every call.
   At 1M calls/day this is 6B input tokens/month on the surface alone.
```

There is a second cost that is less obvious and more painful: **selection accuracy degrades as the surface grows.** Empirically — across model vendors and across tasks — accuracy at picking the *correct* tool drops measurably once the list exceeds roughly 15-20 well-disambiguated tools, and the regression is sharper when peer descriptions overlap. The bigger your surface, the worse each tool's choice rate gets — *even for tools the user always invokes.*

```
   selection accuracy (correct tool picked)
       ↑
   1.0 ┤●●●●  5 tools
       │      ●●●●  10 tools
   0.9 ┤             ●●●●  15 tools
       │                   ●●●  20 tools
   0.8 ┤                        ●●  30 tools
       │                              ●●  50 tools
   0.7 ┤                                    ●  100 tools
       └─────────────────────────────────────────────→  # tools
       (approximate; varies by model, naming discipline, and overlap)
```

Two costs — input tokens, selection accuracy — both monotonic in surface size. The classical engineer's reflex *"more tools = more capability"* produces worse systems past a knee. The right reflex is **the smallest surface that covers the workload.**

The pattern that buys lower per-call cost *and* higher selection accuracy is the **router**: expose one tool that names the categories of tool. The model picks a category; the harness loads the tools for that category and re-asks. Two-stage selection.

```
              ┌──────────────────────────────────────┐
              │  CALL 1 — surface size: 1 tool       │
              │  ┌────────────────────────────────┐  │
              │  │  route(category)               │  │
              │  │  categories:                   │  │
              │  │    - user_management           │  │
              │  │    - billing                   │  │
              │  │    - support_actions           │  │
              │  │    - reporting                 │  │
              │  │    - account_lookup            │  │
              │  └────────────────────────────────┘  │
              └────────────────┬─────────────────────┘
                               │ model picks: "billing"
                               ▼
              ┌──────────────────────────────────────┐
              │  CALL 2 — surface size: 6 tools      │
              │   (only billing tools loaded)        │
              │  ┌────────────────────────────────┐  │
              │  │  list_invoices                 │  │
              │  │  fetch_invoice                 │  │
              │  │  propose_refund                │  │
              │  │  cancel_subscription           │  │
              │  │  apply_credit                  │  │
              │  │  send_invoice_email            │  │
              │  └────────────────────────────────┘  │
              └──────────────────────────────────────┘
```

What you bought:

| Lever | Before (flat 30) | After (router + 6) |
| --- | --- | --- |
| Surface tokens per call | ~6,000 | ~1,400 |
| Tools the model picks from | 30 (overlapping) | 6 (disambiguated) |
| Selection accuracy | ~0.80 | ~0.94 |
| Per-day surface cost (1M calls) | $3.00 | $0.70 |

What you paid:

- **One extra round trip per logical user turn.** Real on a chat product; negligible on an async assistant.
- **A new prose artifact to maintain.** Category descriptions are now load-bearing, in the same way tool descriptions are. Treat them with the same review discipline.
- **A slightly more complex trace.** Your observability has to thread `route → execute`. Cheap, but real.

The shape generalizes. Nothing forces the router to be one level deep — on large surfaces I have run two-level routes (`category → subcategory → tools`) and the math keeps working, as long as every layer's set is small and well-disambiguated. The point is not the depth; it is that **the surface should be a tree the model navigates, not a flat list it scans.**

> **The staff-level question** is not *"what tools should I expose?"* It is *"what is the smallest set of tools that, for any given turn, the model needs to see right now to do the next correct thing?"* Surface design is a token-budget and accuracy-budget decision before it is a feature decision.

The next beat takes the question one level further: should this action be a tool at all?

## Not Every Action Belongs Behind A Tool

Classify every action you might expose by **reversibility** and **blast radius.** Four categories cover everything I have shipped:

| Category | Examples | Tool exposure |
| --- | --- | --- |
| **Read-only** | `fetch_invoice`, `get_user_status`, `list_recent_orders` | Expose directly. Auth still applies. |
| **Write, bounded, idempotent** | `add_tag(user_id, tag)`, `set_preference(key, value)` | Expose with schema + idempotency key. |
| **Write, destructive, reversible** | `cancel_subscription`, `archive_user`, `refund_charge` | Expose as **propose + execute** split. |
| **Write, destructive, irreversible** | `delete_user`, `transfer_funds`, `send_legal_notice` | **Never** expose direct execute. Propose only; human approves. |

The bottom two rows are the staff-level move. **Destructive actions get a propose-confirm-execute split**, not a direct tool. The model never invokes the irreversible action. The model invokes a `propose_X` tool that creates a *pending* action in your system; a human (or, for reversible-destructive, a different policy gate) approves; the real execution happens out-of-band, often asynchronously.

```
   ┌──────────────────────────────────────────────────────────────────┐
   │  The propose-confirm-execute pattern                             │
   └──────────────────────────────────────────────────────────────────┘

      model                     harness                      human
        │                          │                            │
        │ call propose_user_       │                            │
        │   deletion(user_id,      │                            │
        │   reason)                │                            │
        │ ─────────────────────────▶                            │
        │                          │ create pending ticket      │
        │                          │ #4711, state = PROPOSED    │
        │                          │                            │
        │ return: pending #4711    │                            │
        │ ◀─────────────────────────                            │
        │                          │ notify reviewer            │
        │                          │ ───────────────────────────▶
        │                          │                            │ review
        │                          │                            │ context
        │                          │                            │ approve
        │                          │ ◀───────────────────────────
        │                          │ state = APPROVED           │
        │                          │ out-of-band execute        │
        │                          │ state = EXECUTED           │
        │                          │                            │
        │ next turn:               │                            │
        │ fetch_pending_ticket     │                            │
        │ ─────────────────────────▶                            │
        │ return: EXECUTED         │                            │
        │ ◀─────────────────────────                            │
        │                          │                            │
        │ inform user:             │                            │
        │ "account was deleted     │                            │
        │  per ticket #4711"       │                            │
```

The model now has **no path** to direct destruction. The worst it can do is file a ticket with bad arguments, which a human catches before the destructive action runs. The user-visible latency is higher; that is the trade. For tools in the bottom row of the table, the trade is unambiguous: you cannot apologize a `delete_user(wrong_id)` into being un-deleted, but you can absorb a five-minute approval wait.

The principle generalizes beyond destruction. **The right question is not *"what tool does the model need?"* It is *"what is the worst thing the model can do if it picks this tool wrongly?"*** Then design the tool — or, more often, the envelope around the tool — so that the worst thing is acceptable.

A checklist before any tool ships:

```
   ┌─────────────────────────────────────────────────────────────┐
   │  Tool readiness checklist                                   │
   ├─────────────────────────────────────────────────────────────┤
   │  □ Is the worst-case wrong call acceptable, reversible, or  │
   │    gated by a human?                                        │
   │  □ Does the description have a WHEN-NOT-TO-CALL section?    │
   │  □ Are destructive args constrained (enum, pattern, or a    │
   │    confirmation_phrase pulled from the user's message)?     │
   │  □ Does layer-3 (intent) validation run before execute?     │
   │  □ Is the name verb-led, unique, and non-overlapping with   │
   │    peers on the surface?                                    │
   │  □ Does the tool fit the smallest viable surface, possibly  │
   │    behind a router?                                          │
   │  □ Is there an eval covering correct-selection AND          │
   │    should-not-be-called?                                    │
   └─────────────────────────────────────────────────────────────┘
```

Any unchecked box is a ship-blocker, not a follow-up. The cost of fixing it after the model has been calling the tool in production for a week is higher than fixing it before, and the reputational risk is non-linear.

> **The staff-level rule:** the model is allowed to *propose* anything. The model is allowed to *execute* only what is bounded, reversible, or trivially auditable. The line between those two categories is the line between the tools you ship and the propose-tools you wrap.

The last beat closes the doc and points at where one tool call becomes a loop — which is the next foundation.

## One Tool Call Is Half A Loop

Six beats. One frame: **the model is the caller, and your prose chose the call.** Collapse to a checklist:

1. **Names are routing.** Verb-led, unique, no semantic overlap with peers. Merge or delete collisions; do not paper over them with more prose.
2. **Descriptions have five sections** — purpose, when-to-call, when-NOT-to-call, side effects, arg semantics. The when-NOT-to-call section prevents most failures. Treat descriptions as code: version them, review them, eval them.
3. **Schemas constrain; harnesses enforce.** Three layers — structural, semantic, intent. Layer 3 is the one teams skip; it is what prevents the 11:47 AM failure.
4. **Narrow your types.** Enums and patterns over free strings. For destructive tools, add a `confirmation_phrase` argument the harness checks against the human's last message.
5. **The surface is not free.** Tools cost input tokens every call, and selection accuracy degrades past ~15-20 well-disambiguated tools. Use a router (or a tree of routers) for any surface larger than that.
6. **Not every action belongs behind a tool.** Reversible-destructive and irreversible actions go behind a propose-confirm-execute split. The model never holds the trigger on the irreversible action.
7. **Eval the surface, not just the tools.** Selection accuracy is a distribution; should-not-be-called is a class. The labeled set is the same artifact `AI-F5` uses for everything else.

That is the staff-level discipline. None of it requires deep ML knowledge. All of it requires treating the *prose* — the names, descriptions, schemas, and the shape of the surface — as load-bearing code that ships into production every time a user types a message.

One more thing before the handoff. Every diagram in this doc showed a *single* tool call: model → harness → tool → result → model. The arrow at the bottom — *model continues with the result* — is the door into the next foundation. Most real systems do not stop after one call. They call a tool, read the result, *call another tool,* read that result, call a third, and keep going until the model decides it has enough to answer. That loop is the **agentic loop**, and it is where cost and latency stop being per-call concerns and start being per-task concerns.

```
                ┌────────────────────────────────────────────┐
                │  The shape AI-F4 takes on:                 │
                │                                            │
                │   model ──▶ tool_a ──▶ result              │
                │     │                                      │
                │     ▼                                      │
                │   model ──▶ tool_b ──▶ result              │
                │     │                                      │
                │     ▼                                      │
                │   model ──▶ tool_c ──▶ result              │
                │     │                                      │
                │     ▼                                      │
                │   model ──▶ "final answer"                 │
                │                                            │
                │  Each arrow is a full round trip. Each     │
                │  round trip pays for the entire surface    │
                │  in input tokens. The math in beat 6       │
                │  multiplies by iteration count.            │
                └────────────────────────────────────────────┘
```

The rest of the AI foundations arc connects in:

| Next foundation | What it adds on top of this doc |
| --- | --- |
| `AI-F1` — Context window economics | The tool surface is slot 2 of the six-slot buffer. The router pattern in beat 6 is the F1-specific cost lever. |
| `AI-F4` — The agentic loop | One tool call is the first half of a loop. F4 is the full loop, with cost and latency budgets per iteration and termination conditions. |
| `AI-F5` — Evals | Tool selection is a distribution: correct-pick rate, should-not-be-called rate, arg-fidelity rate. The labeled set is the regression test. |
| `AI-F6` — Guardrails | Layer 3 (intent) generalizes into the guardrail layer between model output and side-effecting code. |
| `AI-F8` — Observability for LLM apps | Log every tool call: name, args, result, and the user message that triggered it. Drift in selection rates shows up here first. |
| Pattern: **Tool use** | This doc + `AI-F4`. The pattern that wraps the surface above into a complete agentic capability. |

Every doc in that table assumes the reader knows what a tool description is, why the surface costs tokens, and why destructive tools go behind a propose-execute split. They will not re-derive any of it.

The immediate next read for a reader walking the foundations in order is `AI-F4` — **the agentic loop.** This doc gave you one round trip. The next gives you the iteration that turns round trips into a task, and the per-task cost and latency budget that classical systems take for granted and AI systems do not.

> You came into this doc thinking your tools were just RPCs with a new transport. Leave it knowing the **caller** is the part that changed — and that the prose you wrote is the program the new caller runs.
