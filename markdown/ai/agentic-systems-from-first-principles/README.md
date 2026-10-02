# Agentic systems from first principles in Go

This guide builds a Kubernetes investigator in Go. It starts with read-only tools and a small decision loop, then adds evaluation, MCP, caller policy, an approved change path, skills, retrieval, and orchestration.

## Reading path

Each chapter opens with a four-step map. The large label says what happens; the smaller label names the Go type or boundary involved. Read arrows as runtime order, not type inheritance. The note beneath each map gives the distinction worth recalling later.

1. [Building the agent core](01-building-the-agent-core.md)
2. [Building a tool boundary](02-building-a-tool-boundary.md)
3. [Running and recovering a tool call](03-running-and-recovering-a-tool-call.md)
4. [Building the decision loop](04-building-the-decision-loop.md)
5. [Evaluating the agent](05-evaluating-the-agent.md)
6. [Choosing between Kubernetes tools](06-choosing-between-kubernetes-tools.md)
7. [Reading the previous container's logs](07-reading-previous-container-logs.md)
8. [Exposing the tools through MCP](08-exposing-the-tools-through-mcp.md)
9. [Consuming MCP tools from the Go agent](09-consuming-mcp-tools-from-go.md)
10. [Hardening a single-tenant MCP deployment](10-hardening-a-single-tenant-mcp-deployment.md)
11. [Authenticating an internal MCP caller](11-authenticating-an-internal-mcp-caller.md)
12. [Planning a Kubernetes change](12-planning-a-kubernetes-change.md)
13. [Approving and executing a change](13-approving-and-executing-a-change.md)
14. [Packaging a skill in Go](14-packaging-a-skill-in-go.md)
15. [Retrieving runbooks as evidence](15-retrieving-runbooks-as-evidence.md)
16. [Choosing an orchestration pattern](16-choosing-an-orchestration-pattern.md)

For a quick return visit, the chapters fall into five connected pieces:

| Chapters | Keep in mind |
| --- | --- |
| 1–4 | A model proposes; Go checks, executes, records, and builds the next input. |
| 5–7 | Check the path and answer; distinguish Pod status, current logs, and previous logs. |
| 8–11 | MCP moves tool calls between processes; policy, output guards, and caller identity remain separate checks. |
| 12–13 | A plan is not approval. A write needs a reviewed plan and a fresh state check. |
| 14–16 | A skill narrows procedure and tools; retrieval supplies evidence; routing joins the allowed sources. |

The examples use Go and Kubernetes. The same design applies to agents working with other systems.
