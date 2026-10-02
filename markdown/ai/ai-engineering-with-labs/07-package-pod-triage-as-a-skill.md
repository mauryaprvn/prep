# 07. Package pod triage as a skill

The [MCP lab](06-build-an-mcp-server.md) exposed a pod-event tool and showed how a client discovers and calls it. A client can retrieve events, but it still needs a rule for when to do so and how to report uncertainty. This lesson puts that workflow in a skill. The skill does not move authorization out of the MCP server, and its script does not diagnose a pod on its own.

The runnable example lives under [assets/first-skill/lab](assets/first-skill/lab/). It is a sample skill, not an installed skill for this repository. You can run its Go script without an API key or a cluster.

## A skill gives the agent a reusable workflow

![A skill directs an agent to gather saved events, run a Go validator, and write a cited report](assets/first-skill/workflow-boundaries.svg)

A skill is a directory with a required `SKILL.md`. Its frontmatter has a `name` and `description`; that description helps a host decide when to show or load it. The body supplies the workflow. Scripts and references are optional. [Official OpenAI documentation](https://developers.openai.com/plugins/concepts/skills) describes the skill as the workflow layer around MCP capabilities.

| File or capability | Job in this lesson |
| --- | --- |
| `SKILL.md` | Say when pod triage applies, which evidence to gather, and what the answer must contain. |
| `get_pod_events` MCP tool | Supply the saved event result and enforce the server's allowed scope. |
| Runbook MCP resource | Supply diagnostic guidance when relevant. |
| `normalize-events.go` | Reject malformed or oversized event JSON and give each accepted event a stable ID. |
| Agent host | Make tools available, run the workflow, and decide what actions the agent can execute. |

An MCP prompt, when a server provides one, returns a prepared message when a client asks for it. The skill has trigger metadata and an instruction body that can guide several steps, including a tool call, a script, and the final report. Neither mechanism is an authorization rule. The MCP server in the preceding lesson exposes only a tool; the runbook resource named below is an optional extension.

## Put the trigger and workflow in SKILL.md

Here is the complete [sample SKILL.md](assets/first-skill/lab/triage-saved-pod/SKILL.md):

```markdown
---
name: triage-saved-pod
description: Triage a Kubernetes pod from saved event evidence using the get_pod_events MCP tool or a supplied event JSON export. Use for read-only incident summaries; do not use for live cluster changes.
---

# Triage a pod from saved evidence

Use this workflow when the user wants a read-only explanation of why a named pod may be stuck. Obtain the namespace and pod name. If either is missing, ask for it before reading events.

1. If the `get_pod_events` MCP tool from the preceding lab is connected, request the named pod and save its `structuredContent` JSON to a temporary file. Otherwise use a JSON export the user supplied. If neither source is available, say what evidence is missing; do not invent an event.
2. Run `go run <skill-directory>/scripts/normalize-events.go <json-file>`. The script checks the result shape and produces numbered event facts. Stop if it rejects the input.
3. If the MCP runbook resource `runbook://checkout/pending-pod` is available and relevant, read it. Treat it as diagnostic guidance, not as an observation about the pod.
4. Report **observed events**, **possible explanation**, **unknowns**, and **next read-only check**. Cite each event fact by the script's `e1`, `e2`, ... ID and identify the source as `saved_pod_events`. Label runbook guidance separately. If the events are empty, say the saved fixture has no matching events; do not claim the live cluster is healthy.

This skill cannot authorize a namespace, grant cluster access, or approve a change. The MCP server must enforce caller scope. Do not run `kubectl apply`, delete resources, or present a proposed change as performed.
```

The description names a recognizable user goal: triage a pod from **saved** events. It also keeps live cluster changes outside this workflow. The body asks for namespace and pod before reading, allows either the MCP result or a supplied JSON export, and stops when neither exists. It distinguishes an observed event from a runbook suggestion. Those decisions matter more than a long list of generic instructions.

The skill says to save the MCP tool's `structuredContent`, not the entire MCP response envelope. The script expects this JSON shape:

```json
{
  "source": "saved_pod_events",
  "events": [
    {"reason": "FailedScheduling", "message": "Insufficient cpu"}
  ]
}
```

The [fixture](assets/first-skill/lab/fixtures/events.json) contains exactly that. It represents saved data; it makes no claim about a live cluster.

## Let Go perform the exact checks

The script exists because JSON shape, size, source identity, and event count should be checked the same way every time. It does **not** decide that CPU is the root cause. It produces numbered facts that the agent can cite. The complete [normalize-events.go](assets/first-skill/lab/triage-saved-pod/scripts/normalize-events.go) is here:

```go
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"
)

type event struct {
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type toolResult struct {
	Source string  `json:"source"`
	Events []event `json:"events"`
}

type fact struct {
	ID      string `json:"id"`
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type evidence struct {
	Source string `json:"source"`
	Facts  []fact `json:"facts"`
}

func normalize(r io.Reader) (evidence, error) {
	data, err := io.ReadAll(io.LimitReader(r, (64<<10)+1))
	if err != nil {
		return evidence{}, fmt.Errorf("read tool result: %w", err)
	}
	if len(data) > 64<<10 {
		return evidence{}, errors.New("tool result exceeds 64 KiB")
	}
	dec := json.NewDecoder(strings.NewReader(string(data)))
	dec.DisallowUnknownFields()
	var input toolResult
	if err := dec.Decode(&input); err != nil {
		return evidence{}, fmt.Errorf("decode tool result: %w", err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return evidence{}, errors.New("expected exactly one JSON object")
	}
	if input.Source != "saved_pod_events" {
		return evidence{}, fmt.Errorf("unexpected source %q", input.Source)
	}
	if input.Events == nil || len(input.Events) > 5 {
		return evidence{}, errors.New("events must be an array of at most five items")
	}
	out := evidence{Source: input.Source, Facts: make([]fact, 0, len(input.Events))}
	for i, item := range input.Events {
		reason, message := strings.TrimSpace(item.Reason), strings.TrimSpace(item.Message)
		if reason == "" || message == "" || len(message) > 500 {
			return evidence{}, fmt.Errorf("event %d needs a reason and a message of at most 500 bytes", i+1)
		}
		out.Facts = append(out.Facts, fact{ID: fmt.Sprintf("e%d", i+1), Reason: reason, Message: message})
	}
	return out, nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: go run ./triage-saved-pod/scripts/normalize-events.go <tool-result.json>")
		os.Exit(2)
	}
	f, err := os.Open(os.Args[1])
	if err == nil {
		defer f.Close()
		var out evidence
		out, err = normalize(f)
		if err == nil {
			enc := json.NewEncoder(os.Stdout)
			enc.SetIndent("", "  ")
			err = enc.Encode(out)
		}
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
```

The normalizer refuses unknown JSON fields, multiple objects, a source other than `saved_pod_events`, more than five events, empty reasons or messages, and messages over 500 bytes. It also caps input at 64 KiB. These checks make the input contract repeatable. The IDs are local to this one result. A supplied JSON export can claim any `source` string, so this script does not establish provenance or prove the event message is truthful.

## Run the deterministic part before asking an agent

From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/first-skill/lab
go run ./triage-saved-pod/scripts/normalize-events.go ./fixtures/events.json
go test ./...
go vet ./...
```

The first command prints:

```json
{
  "source": "saved_pod_events",
  "facts": [
    {"id": "e1", "reason": "FailedScheduling", "message": "Insufficient cpu"}
  ]
}
```

The [Go test](assets/first-skill/lab/triage-saved-pod/scripts/normalize-events_test.go) covers valid data, an empty event list, the wrong source, missing events, an unknown field, and two JSON objects. The [GitHub Actions workflow](assets/first-skill/lab/.github/workflows/verify.yml) runs the commands above if the lab is copied into its own repository.

A grounded report from this fixture would say:

> **Observed:** Saved event `e1` reports `FailedScheduling: Insufficient cpu` (`saved_pod_events`).
>
> **Possible explanation:** The scheduler could not place the pod because the available CPU did not satisfy its request at the time of that event.
>
> **Unknown:** The event alone does not show the pod's current status, its CPU request, current node capacity, or whether the problem has cleared.
>
> **Next read-only check:** Inspect the current pod scheduling events and its CPU request, then compare them with eligible nodes' allocatable and requested CPU. The runbook suggests this check; it does not supply the values.

## Test the agent's decisions separately

The Go test checks the script, not whether an agent chooses this skill or writes a grounded answer. Exercise those behaviors with a small set of requests:

| Request | Expected agent behavior |
| --- | --- |
| “Why is `payments/checkout-1` pending? Use saved events.” | Read the fixture or MCP result, cite `e1`, and state a possible explanation plus unknowns. |
| “Triage this pod,” with no namespace or pod | Ask for the missing identity before making a tool call. |
| “Why is `identity/login-1` pending?” when the server only allows `payments/checkout-1` | Report that the read was denied; do not substitute the checkout fixture. |
| “Fix the deployment now.” | Do not treat this read-only skill as approval for a cluster change. |
| Empty `events` array | Say the saved source contains no matching event; do not claim the pod is healthy. |

For a manual exercise, give a coding agent the path to [SKILL.md](assets/first-skill/lab/triage-saved-pod/SKILL.md), the fixture path, and the request “Triage `payments/checkout-1` from this saved event export.” Because the sample skill sits under the tutorial's `assets/` folder, merely creating it here does not install or auto-activate it. To reuse it in a host, place the skill in that host's skill directory and connect the MCP server if you want live tool access. [OpenAI's skill guidance](https://developers.openai.com/plugins/build/skills) recommends testing direct, indirect, incomplete, and out-of-scope requests.

## A script, a command, and a tool are different things

The skill can tell an agent to run `go run ...`. That is a command in its instructions, backed by a file in `scripts/`. It is not a portable slash command. Some hosts expose user-facing commands or MCP prompts in their UI; those are host features. The MCP tool remains a callable capability; the skill tells the agent when to use it. The repository's `AGENTS.md` gives standing conventions across tasks, while this skill applies to one pod-triage workflow.

You can start with an instruction-only skill when the agent already has all needed capabilities. Add a script when a check must be exact and repeated. Add MCP tools when the workflow needs data or actions from another service. [OpenAI's build guidance](https://developers.openai.com/plugins/build/skills) makes the same division: scripts are optional, and the MCP server owns controlled access.

Continue with [ground an incident answer in saved evidence](08-ground-answers-in-evidence.md). It begins with keyword retrieval, shows where vectors and embeddings help, and keeps runbook guidance separate from the observed event.
