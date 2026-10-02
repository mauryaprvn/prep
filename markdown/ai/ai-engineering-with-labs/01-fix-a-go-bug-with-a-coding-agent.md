# 01. Fix a Go HTTP handler with a coding agent

In this exercise, a coding agent edits a Go HTTP handler. The useful skill is giving it a small, checkable task and deciding whether its change is sound.

The lab needs Go 1.22 or newer. It uses the standard library, saved events, and no API key. The coding agent can be whichever tool you already use.

## A request for one namespace returns another namespace's events

The handler accepts `GET /events?namespace=payments`. Its response should contain only `payments` events. The starter code also returns an `identity` event. In a real service, this would be a data-isolation bug.

The runnable files are [events.go](assets/first-go-bug-fix/starter/events.go), [events_test.go](assets/first-go-bug-fix/starter/events_test.go), and [go.mod](assets/first-go-bug-fix/starter/go.mod). From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/first-go-bug-fix/starter
go test ./...
```

The test should fail for two cases: `payments` includes an `identity` event, and an unknown namespace returns all events instead of an empty list. The tests for a missing namespace and an unsupported HTTP method already pass. That split tells you where to look: request validation works; result selection does not.

> [!NOTE]
> The starter is deliberately red. Its [GitHub Actions workflow](assets/first-go-bug-fix/starter/.github/workflows/verify.yml) will also fail until the handler is fixed.

## The test states the behavior the agent must preserve

The fixture has two `payments` events with an `identity` event between them. Read the test below before asking for a change.

The `payments` case expects the first and third events, in that order. The unknown-namespace case expects `[]`. Those are executable acceptance criteria. `go test` can check them without interpreting the agent's explanation.

The handler below appends every event. The missing condition is easy to spot here. That lets you focus on the workflow: capture the failure, ask for a focused fix, and review the result. The same steps matter more when the defect is harder to see.

## Copy the handler and the failing test

The handler is short enough to show in full. Copy this into `events.go`:

```go
package events

import (
	"encoding/json"
	"net/http"
	"strings"
)

type Event struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Reason    string `json:"reason"`
}

type Handler struct {
	events []Event
}

func NewHandler(events []Event) http.Handler {
	return &Handler{events: append([]Event(nil), events...)}
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		w.Header().Set("Allow", http.MethodGet)
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	namespace := strings.TrimSpace(r.URL.Query().Get("namespace"))
	if namespace == "" {
		http.Error(w, "namespace is required", http.StatusBadRequest)
		return
	}

	matches := make([]Event, 0)
	for _, event := range h.events {
		matches = append(matches, event)
	}

	body, err := json.Marshal(matches)
	if err != nil {
		http.Error(w, "encode events", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_, _ = w.Write(append(body, '\n'))
}
```

The namespace test below is the one that exposes the bug. Copy it into `events_test.go`:

```go
package events

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"testing"
)

func TestListEventsFiltersByNamespace(t *testing.T) {
	handler := NewHandler([]Event{
		{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
		{Namespace: "identity", Pod: "login-1", Reason: "OOMKilled"},
		{Namespace: "payments", Pod: "checkout-2", Reason: "FailedScheduling"},
	})

	tests := []struct {
		name       string
		namespace  string
		wantEvents []Event
	}{
		{
			name:      "only requested namespace",
			namespace: "payments",
			wantEvents: []Event{
				{Namespace: "payments", Pod: "checkout-1", Reason: "BackOff"},
				{Namespace: "payments", Pod: "checkout-2", Reason: "FailedScheduling"},
			},
		},
		{
			name:       "unknown namespace has no events",
			namespace:  "unknown",
			wantEvents: []Event{},
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			request := httptest.NewRequest(http.MethodGet, "/events?namespace="+tt.namespace, nil)
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, request)

			if response.Code != http.StatusOK {
				t.Fatalf("status = %d, want 200", response.Code)
			}

			var got []Event
			if err := json.Unmarshal(response.Body.Bytes(), &got); err != nil {
				t.Fatalf("decode response: %v", err)
			}
			if !reflect.DeepEqual(got, tt.wantEvents) {
				t.Fatalf("events = %#v, want %#v", got, tt.wantEvents)
			}
		})
	}
}
```

The runnable lab also tests missing namespaces and unsupported methods. Those checks cover existing behavior, so keep them when you ask an agent to make the fix. For a new directory, add this `go.mod`:

```go.mod
module example.com/events-lab

go 1.22
```

## Give the agent a bounded repair task

Open the starter directory in your coding tool. Give the agent this request:

> In `events.go`, fix `GET /events?namespace=...` so it returns only events from the requested namespace. The existing tests define the response behavior. Keep the public types, status codes, event order, and JSON response shape. Change only what the fix requires. Run `go test ./...` and `go vet ./...`. Report the failing tests before the change, the commands after the change, and every file you edited.

The request names an outcome, a boundary, and verification commands. It does not prescribe the exact line to write. That leaves the agent room to implement the fix while giving you enough evidence to review it.

> [!CAUTION]
> Do not ask the agent to "make the tests pass" without the behavior requirement. Deleting or weakening a test can make CI green while the handler still leaks events.

## Review the patch through two independent checks

![A patch needs a passing test and a diff review](assets/first-go-bug-fix/review-loop.svg)

Run the commands yourself after the agent finishes:

```bash
go test ./...
go vet ./...
```

Then inspect the diff in your coding tool or with `git diff` if the lab is in a Git repository. Check that the handler compares `event.Namespace` with the requested `namespace` before appending. It should preserve the original order of matching events and return `[]` when there are no matches. The tests should remain intact.

The smallest correct change is close to this:

```diff
 for _, event := range h.events {
+    if event.Namespace != namespace {
+        continue
+    }
     matches = append(matches, event)
 }
```

This reference diff is here for review after your attempt. A different implementation is acceptable if it satisfies the same contract and keeps the patch focused.

> [!CAUTION]
> This lab checks filtering, not authorization. A production handler must derive the caller's allowed namespaces from authenticated identity. A query parameter cannot grant access by itself.

## Let GitHub Actions repeat the deterministic checks

The starter includes this [workflow file](assets/first-go-bug-fix/starter/.github/workflows/verify.yml):

```yaml
name: Verify Go handler

on:
  push:
  pull_request:

permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-go@v6
        with:
          go-version-file: go.mod
          cache: false
      - run: go test ./...
      - run: go vet ./...
```

If you copy `starter/` into its own GitHub repository, this file belongs at `.github/workflows/verify.yml` and runs on pushes and pull requests. Inside this study repository it is an example nested under the lab, so it does not create a repository-wide workflow. The workflow runs the same deterministic checks you ran locally. It does not replace reviewing the patch or testing the authorization boundary in a real service. GitHub documents the [Go setup action](https://github.com/actions/setup-go) and [checkout action](https://github.com/actions/checkout) used here.

## Tests check behavior; diff review checks scope

The agent proposed a patch. The table test checked the namespace contract. Your diff review checked the scope of the edit and the behavior it preserved. CI can repeat the commands for the next change. The agent's summary is useful, but the tests and diff provide the evidence for accepting its work.

The next lesson can move one layer down: a plain Go program that sends a request to a model API and reads the response. That will show what the coding tool's model boundary looks like before we build a tool loop ourselves.
