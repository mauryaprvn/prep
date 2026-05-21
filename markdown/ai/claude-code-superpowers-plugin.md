# Superpowers — The Claude Code Plugin

*An in-depth tutorial: what it is, how it works, how to use it, and how to write your own skills.*

> **A note on accuracy.** Superpowers moves fast — version numbers, exact slash commands, marketplace names, and the exact set of bundled skills change between releases. Treat the commands here as the current *shape* of things and check the `obra/superpowers` repository README for exact syntax when you install. The concepts below are stable; the surface details are not.

---

## What Superpowers is

Superpowers is an open-source plugin for Claude Code, created by Jesse Vincent (GitHub: `obra`), released in 2025 under the MIT license. It is one of the most widely used Claude Code plugins.

The single sentence that captures it, from the project itself: **Superpowers does not give Claude new capabilities — it gives Claude discipline.**

That distinction is the whole point. Claude Code can already read files, run commands, and edit code. What it lacks out of the box is the *process* a senior engineer follows: clarify the requirement before designing, validate the design before planning, plan before coding, write the test before the implementation, review before moving on. Superpowers installs that process as a library of **skills** and wires it into every session.

## The problem it solves

Out of the box, Claude Code behaves like an eager junior developer. You describe a feature; it starts editing files within seconds. It is fast and often right — but it skips the steps that catch expensive mistakes: it quietly assumes the ambiguous parts of your request, it designs as it types, and it tests afterward, if at all.

Superpowers reshapes that into the loop a senior engineer runs:

| Vanilla Claude Code | With Superpowers |
|---|---|
| Reads the request, starts coding | Asks clarifying questions, drafts a design, waits for sign-off |
| Designs while typing | The design is a reviewed artifact before any code exists |
| Tests alongside, or afterward | Test first — no production code without a failing test |
| One pass, then you review | Code review built in between every task |

Nothing here is a new *ability*. It is the same Claude, made to slow down at the right moments.

## Background: what a Claude Code plugin is

A **plugin** is a distribution package that can bundle any of: skills, slash commands, subagents, hooks (such as a SessionStart hook), and MCP servers. A **marketplace** is simply a git repository that catalogs plugins so Claude Code can discover, install, and update them. Superpowers is a plugin; `obra/superpowers-marketplace` is the marketplace that distributes it.

## Installing it

These are slash commands, run inside a Claude Code session — not shell commands:

```
/plugin marketplace add obra/superpowers-marketplace
/plugin install superpowers@superpowers-marketplace
```

Then restart the session. Superpowers may also be available from the official Anthropic marketplace — running `/plugin` opens the browser where you can check. If `/plugin` is not recognized at all, your Claude Code is too old: update it (`npm update -g @anthropic-ai/claude-code`) and restart.

On a successful start you will see the SessionStart hook report success. That hook is how Superpowers makes Claude aware of its skill library at the beginning of each session.

## The skills system — the heart of it

Everything Superpowers does is built from **skills**. A skill is a folder containing a `SKILL.md` file: YAML frontmatter plus a markdown body.

```markdown
---
name: test-driven-development
description: Enforce RED-GREEN-REFACTOR — write a failing test, watch it
  fail, write minimal code, watch it pass, then commit. Use when
  implementing any new behavior.
---

# Test-Driven Development

## The iron law
No production code without a failing test first.

## Process
1. Write a test that fails (RED).
2. Write the minimal code to make it pass (GREEN).
3. Refactor while the test stays green (REFACTOR).
4. Commit.

## Anti-patterns
- Writing code first, tests after.
- Tests that pass without actually exercising the behavior.
```

You have already seen this exact format in this repository: `writing-beats/SKILL.md` is a skill, with the same `name` / `description` frontmatter. That is not a coincidence — Superpowers uses Claude Code's *native* skills mechanism. It does not invent a new system; it ships a large, carefully written library of skills for it.

Two ideas make the system work:

**Progressive disclosure.** Loading every skill's full text into the context window would be wasteful. Instead, only the lightweight frontmatter — `name` and `description` — is loaded up front, so Claude knows *what skills exist and when each one applies*. The full body of a skill is pulled in only when Claude decides it is relevant. This makes the `description` field the most important line in a skill: it is the trigger.

**Composition.** Skills reference other skills instead of duplicating instructions. The execution skill calls the code-review skill; the debugging skill may call others. Small skills compose into whole workflows.

Skills mostly activate **automatically** — Claude matches the situation against the loaded skill descriptions and pulls in whatever fits. You can also invoke one explicitly (by its namespaced name, e.g. `superpowers:brainstorming`) when you want to force it.

## The core workflow

Superpowers' headline contribution is a structured development cycle: three phases, each with a gate where you, the human, sign off.

**1 · Brainstorming.** When you bring a feature, Superpowers does not start coding. It interrogates the request — Socratic questions about the parts you left vague — and turns it into a **design**, shown back to you in chunks short enough to actually read. *Gate: you approve the design before anything proceeds.* This is where most ambiguity dies.

**2 · Planning.** The approved design is broken into a sequence of small, concrete tasks — each one a few minutes of work, naming the exact files to touch and how to verify it. The plan is itself an artifact you can read and correct. *Gate: a wrong design yields a wrong plan, so the plan is checked back against your original request before any code is written.*

**3 · Implementation.** Tasks are executed — often by dispatching a fresh subagent per task, each with a clean context, so independent tasks can run in parallel. Inside each task the TDD skill applies: failing test first, minimal code, commit. Each finished task is **code-reviewed** before the next begins. Git worktrees keep the work isolated from your main branch until it is done.

The shape — *clarify → design → plan → test → implement → review* — is deliberately the discipline of a careful engineer, enforced by tooling instead of by willpower.

## Notable skills in the library

| Skill | What it enforces |
|---|---|
| brainstorming | Refine a vague request into an approved design before coding |
| writing-plans | Break a design into small, individually verifiable tasks |
| test-driven-development | RED-GREEN-REFACTOR; no code without a failing test |
| systematic-debugging | Find the root cause before applying any fix |
| using-git-worktrees | Isolate work on a branch; confirm a clean test baseline first |
| requesting-code-review | Review each completed task against the plan |
| subagent-driven-development | One fresh subagent per task; run independent tasks in parallel |

The two "iron laws" worth memorizing: *no production code without a failing test first*, and *no fix without a root-cause investigation first*.

## A short walkthrough

```
You:  Add password reset to our auth service.

Superpowers (brainstorming):
  Before coding — email or SMS link? Token lifetime?
  Invalidate old tokens when a new one is requested? Rate limiting?
  [drafts a design, shows it back in short sections]

You:  Approved.

Superpowers (writing-plans):
  Task 1: reset-token model + expiry   (exact file, ~4 min)
  Task 2: POST /forgot-password        (tests listed)
  Task 3: POST /reset-password         (tests listed)
  Task 4: email templates
  Task 5: end-to-end integration test
  [shows the plan]

You:  Approved.

Superpowers (execution):
  - creates a git worktree, confirms the suite passes clean
  - per task: failing test -> minimal code -> commit -> code review
  - reports back when the branch is green and reviewed
```

The interaction cost to you is two approvals. In exchange, the feature arrives designed, planned, tested, and reviewed — instead of a fast first draft you now have to audit.

## Writing your own skill

The skill format is simple enough to extend, and a custom skill is how you teach Claude *your* team's conventions. Create a folder with a `SKILL.md`:

```markdown
---
name: api-error-conventions
description: Apply our standard API error shape and status codes. Use
  whenever adding or changing an HTTP endpoint's error handling.
---

# API error conventions

## When to use
Any time an endpoint can return a non-2xx response.

## Rules
1. The error body is always `{"error": "<machine_code>"}`.
2. `4xx` for client faults, `5xx` only for genuine server faults.
3. Never leak a stack trace or an internal message to the client.

## Examples
[one correct response, one incorrect response, side by side]

## Anti-patterns
- Returning a bare string instead of the error object.
- Using 200 with an error field in the body.
```

Place it where Claude Code looks for skills: a personal skill goes under `~/.claude/skills/<name>/`; a team skill ships inside a plugin committed to your repository, so everyone gets it.

Best practices — most of which Superpowers itself demonstrates:

- **The `description` is the trigger.** Claude decides whether to load the skill from this line alone. Write it to say *when* to use the skill, concretely — not merely what it is.
- **Show, don't only tell.** Include a worked example and explicit anti-patterns. Models follow examples more reliably than prose rules.
- **Compose, don't duplicate.** Reference an existing skill instead of re-explaining it.
- **Keep the body focused.** Push long reference material into separate files the skill links to, so the loaded body stays small.
- **Iterate.** Write a little, trigger it in a real session, watch what Claude actually does, then adjust the wording.

## Honest caveats

- **Garbage design in, garbage plan out.** The plan faithfully implements the design; if you approved a flawed design, the plan inherits the flaw. The brainstorming gate is where you must genuinely engage — skim the design and you forfeit the method's main benefit.
- **It cannot plan what it cannot foresee.** Environment-specific bugs ("crashes on Windows only") are not plannable up front. For those, debug first, then hand Superpowers the root cause to implement the fix.
- **Context cost.** Loading the skill library's metadata consumes a slice of the context window every session. Worth it for real features; pure overhead for trivial ones.
- **It moves fast.** Commands, version numbers, and which skills ship all change between releases — verify against the repo README rather than trusting any tutorial, including this one.
- **Cosmetic hook noise.** On some platforms the SessionStart hook can print a harmless error while still working correctly.

## When to use it — and when not to

Superpowers earns its ceremony on **real features**: multi-file work, anything where a missed requirement is expensive, anything you would want designed and reviewed anyway. It is *overkill* for a one-line fix, a config tweak, or throwaway exploration — there, the brainstorm-plan-review loop costs more than the change itself. Use it where the discipline pays for itself, and skip it where it does not. That judgment is yours: the plugin will happily run the full ceremony on a typo if you let it.

---

## Further reading

- `obra/superpowers` — the plugin repository and authoritative README.
- `obra/superpowers-marketplace` — the marketplace used to install it.
- Jesse Vincent's blog at `blog.fsck.com` — the original "Superpowers" write-ups explaining the motivation and how the methodology evolved.
