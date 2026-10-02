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
