# orders lab

Starting repo for [daily-use-coding-agents.md](../../../markdown/ai-engineering/daily-use-coding-agents.md). Copy it out of the prep repo before you start, so the agent works in its own git history:

```bash
cp -R labs/ai-engineering/orders ~/labs/orders
cd ~/labs/orders && git init -q && git add -A && git commit -qm "lab start"
make check
```

What is here:

- `cmd/orders`: HTTP server with `GET /healthz` and `GET /orders`.
- `internal/health`: the liveness handler and its table-driven test.
- `internal/store`: `Pool.Ping` dials `DB_ADDR` over TCP, a stand-in for a database pool.
- `charts/orders`: Deployment, Service, and a throwaway Postgres (`db.enabled`).
- `scripts/agent-hooks`: hook scripts for Claude Code and Codex CLI, wired up in step 7 of the note.
- `Makefile`: `check`, `kind-up`, `image`, `deploy`, `db-down`, `db-up`. Set `HELM=/path/to/helm` if the first `helm` on your PATH is older than v3.
