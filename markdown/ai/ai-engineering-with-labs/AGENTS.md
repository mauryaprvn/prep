# AI Engineering Labs Instructions

Rules for the AI engineering track in this folder. They add to the root
`AGENTS.md` and win where the two differ.

## Scope And Source Of Truth

- The track is about using AI as a developer: prompts, skills, agents, MCP,
  hooks, and production integration. It is not about model research.
- `00-ai-engineering-roadmap.md` is the source of truth. Read it first, and write
  one phase note at a time, with the filenames it lists.
- Keep examples in Go and Kubernetes. The track grows one Go project, `ktriage`,
  a Kubernetes failure-triage CLI and later a service, tested on a kind cluster
  with planted failures.

## Notes Are Labs

- Write each note as a lab: a runnable repo, commands and prompts to paste, and
  what to check afterwards. Keep theory to a line or two.
- Give each phase a starter repo under `labs/ai-engineering/<name>/` (Phase 1
  uses `labs/ai-engineering/orders`).
- Test every command, script and config before you publish the note.
- Do not commit build output. Go binaries in note `lab/` folders are ignored by
  `.gitignore`; build them into a temporary folder when you can.

## Claude Code And Codex Parity

- Wherever Claude Code appears, name the OpenAI Codex CLI equivalent. In prose,
  write it inline, for example "(Codex: `/plan`)". In code, put the two versions
  in tabs with the `:: tab Title` syntax (root `AGENTS.md`, Typora Constraints).
- Check Codex details against the local `codex --help` and the official docs. Do
  not rely on memory. Useful checks: `codex execpolicy check --rules <abs path>`
  tests rules offline, and `CODEX_HOME=<tmp> codex exec --strict-config`
  validates the TOML config.

## Cluster Safety

- Never run `helm` or `kubectl` without an explicit `--kube-context` or
  `--context`. The default context on this machine is a remote cluster.
- `/usr/local/bin/helm` is Helm v2, which contacts Tiller. Use the Helm v3
  binary that the lab names.
