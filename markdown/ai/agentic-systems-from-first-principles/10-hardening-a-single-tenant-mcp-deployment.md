# Hardening a single-tenant MCP deployment

Our agent can now call an MCP server. That does not, by itself, make the server safe to run against a real cluster. Suppose the previous container printed a database password beside its failure message. Chapter 9's client would put that text in the journal before the model filter saw it. The server needs to decide what may leave its process.

We will harden one deliberately narrow setup: one trusted Go agent launches one local stdio MCP server, and the workload may read only the `checkout` namespace. This is not a design for several users sharing one server. In particular, stdio does not tell the server which human asked the agent a question.

![Chapter map: workload identity, guarded read, output filtering and audit, reply](assets/chapter-map-10.svg)

> [!NOTE]
> This deployment has one workload identity. The guard controls output and audit, but it cannot identify a separate human caller.

The diagram has three checks with different jobs. The Go dispatcher checks the requested namespace. An output guard checks what the server returns. Kubernetes RBAC checks what the workload's credential may read. None of these checks turns model text into an identity.

> [!IMPORTANT]
> A subprocess is a code boundary, not a credential boundary. If the agent and MCP server run in the same container, the agent can usually access the mounted ServiceAccount token too. This chapter assumes the entire container is trusted. A compromised agent process is limited by the ServiceAccount's RBAC, not by MCP.

## Decide whose identity is being checked

![A single workload calls its local MCP server; the guarded server filters tool output, writes metadata-only audit records, and reads Kubernetes through a namespaced ServiceAccount](assets/single-tenant-mcp-boundary.svg)

There are three possible actors in a request, but this deployment can prove only one of them to Kubernetes:

| Actor | What this setup knows |
| --- | --- |
| Human asking a question | The MCP stdio call contains no verified human identity. |
| Go agent process | It launched the local server; a configured server label can describe the workload, but is not authentication. |
| Kubernetes ServiceAccount | The API server authenticates the credential used by `client-go` and applies RBAC. |

This distinction matters for audit records. We can truthfully record that the `investigator` workload tried `get_pod_logs` in `checkout`. We cannot claim that Alice did so unless an authenticated front door binds Alice to this run and passes that identity through a verified channel. Do not put a `user` field supplied by the model into the audit record and call it attribution.

For this setup, give the workload a dedicated ServiceAccount and a namespaced Role. The two existing tools call `get` on `pods` and on the `pods/log` subresource; they do not need `list`, `watch`, or writes. Kubernetes documents the slash notation for subresources in [RBAC rules](https://kubernetes.io/docs/reference/access-authn-authz/rbac/#referring-to-resources).

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: investigator-reader
  namespace: checkout
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: investigator-reader
  namespace: checkout
rules:
  - apiGroups: [""]
    resources: ["pods", "pods/log"]
    verbs: ["get"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: investigator-reader
  namespace: checkout
subjects:
  - kind: ServiceAccount
    name: investigator-reader
    namespace: checkout
roleRef:
  kind: Role
  name: investigator-reader
  apiGroup: rbac.authorization.k8s.io
```

Set the Pod's `spec.serviceAccountName` to `investigator-reader`. The RoleBinding grants this ServiceAccount the Role in `checkout`; it does not grant a cluster-wide read. Have an administrator verify the intended permissions before deployment, for example with `kubectl auth can-i get pods/log -n checkout --as=system:serviceaccount:checkout:investigator-reader`. That impersonation check tests RBAC policy; it does not test your application's namespace guard. Also check that the same identity cannot read `pods/log` in another namespace.

> [!CAUTION]
> This identity can still read logs from every Pod in `checkout`. If that is too broad, the answer is a narrower workload or a different authorization design, not a stronger prompt. Treat container logs as potentially sensitive even when the read is allowed.

## Use the Pod credential without a copied kubeconfig

The chapter 8 server requires `-kubeconfig` for local use. In a Pod, `client-go` can obtain its configuration from the Pod's ServiceAccount through `rest.InClusterConfig()` ([client-go documentation](https://pkg.go.dev/k8s.io/client-go/rest#InClusterConfig)). Keep the explicit kubeconfig path for local development, but make it optional when the server runs in-cluster.

In `cmd/kube-investigator-mcp/main.go`, add `k8s.io/client-go/rest` to the imports. Change the flag validation so `-namespace` is still required but `-kubeconfig` is optional:

```go
if strings.TrimSpace(*namespace) == "" || flag.NArg() != 0 {
	log.Fatal("provide -namespace and no positional arguments")
}
```

Replace the old config construction with:

```go
var config *rest.Config
var err error
if *kubeconfig == "" {
	config, err = rest.InClusterConfig()
} else {
	config, err = clientcmd.BuildConfigFromFlags("", *kubeconfig)
}
if err != nil {
	log.Fatal(err)
}
```

Do not silently fall back to a developer's home kubeconfig when in-cluster configuration fails. The Pod must fail to start if its intended credential is absent.

This change makes the Kubernetes identity explicit in deployment, but it does not authenticate individual MCP calls. Both the agent and child server still share one trust domain if they run in the same container.

## Filter before a result crosses MCP

The status tool already returns a small projection instead of a full Pod object. We will also restrict its free-text reason fields to known values. Logs are harder: a 64 KiB bound stops oversized output, but it cannot tell a diagnostic code from a secret. A regex that replaces strings resembling passwords would give us false confidence.

For this exercise, assume the application emits newline-delimited JSON diagnostic records with only `event` and `component`. The server will accept a small fixed vocabulary and reject the *entire read* if any line has another field or value. This is an application-specific contract, not a universal log sanitizer. If your workloads do not emit this format, do not enable the log tool against their production logs until you have a projection you can test.

We also want an audit record for each attempted and completed call. The record contains the configured server label, fixed namespace, tool name, stage, and outcome. It contains no Pod name, arguments, log text, or raw error. The audit sink writes JSON to `stderr`, because `stdout` belongs to the MCP stdio transport.

Put this in `guarded_mcp_source.go` in package `investigator`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"sync"
	"time"
)

type MCPAuditRecord struct {
	At        time.Time `json:"at"`
	ServerID  string    `json:"server_id"`
	Namespace string    `json:"namespace"`
	Tool      string    `json:"tool"`
	Stage     string    `json:"stage"`
	Outcome   string    `json:"outcome"`
}

type MCPAuditSink interface {
	Record(MCPAuditRecord) error
}

type JSONMCPAuditSink struct {
	Out io.Writer
	mu  sync.Mutex
}

func (s *JSONMCPAuditSink) Record(record MCPAuditRecord) error {
	if s == nil || s.Out == nil {
		return errors.New("audit output is not configured")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	return json.NewEncoder(s.Out).Encode(record)
}

type GuardedMCPSource struct {
	Registry  *Registry
	ServerID  string
	Namespace string
	Audit     MCPAuditSink
}

func (g *GuardedMCPSource) Definitions() []ToolDefinition {
	if g == nil || g.Registry == nil {
		return nil
	}
	return g.Registry.Definitions()
}

func (g *GuardedMCPSource) Execute(
	ctx context.Context, call ToolCall,
) (ToolResult, error) {
	if g == nil || g.Registry == nil || g.Audit == nil ||
		g.ServerID == "" || g.Namespace == "" {
		return ToolResult{}, errors.New("MCP boundary is not configured")
	}
	base := MCPAuditRecord{
		At: time.Now().UTC(), ServerID: g.ServerID,
		Namespace: g.Namespace, Tool: call.Name,
	}
	attempt := base
	attempt.Stage, attempt.Outcome = "attempt", "started"
	if err := g.Audit.Record(attempt); err != nil {
		return ToolResult{}, errors.New("audit write failed before tool call")
	}

	dispatcher := Dispatcher{
		Registry: g.Registry,
		Policy:   NamespacePolicy{Allowed: g.Namespace},
		Timeout:  DefaultToolTimeout,
	}
	result, readErr := dispatcher.Execute(ctx, call)
	if readErr == nil {
		switch call.Name {
		case "get_pod_status":
			result.Text, readErr = projectPodStatus(result.Text)
		case "get_pod_logs":
			result.Text, readErr = projectDiagnosticLogs(result.Text)
		}
	}
	completion := base
	completion.At = time.Now().UTC()
	completion.Stage, completion.Outcome = "complete", "ok"
	if readErr != nil {
		completion.Outcome = "failed"
	}
	if err := g.Audit.Record(completion); err != nil {
		return ToolResult{}, errors.New("audit write failed after tool call")
	}
	if readErr != nil {
		return ToolResult{}, errors.New("read failed or output was not approved")
	}
	return result, nil
}

func projectPodStatus(raw string) (string, error) {
	var snapshot PodSnapshot
	if err := json.Unmarshal([]byte(raw), &snapshot); err != nil {
		return "", errors.New("invalid pod status projection")
	}
	switch snapshot.Phase {
	case "Pending", "Running", "Succeeded", "Failed", "Unknown":
	default:
		snapshot.Phase = "Unknown"
	}
	for i := range snapshot.Containers {
		item := &snapshot.Containers[i]
		switch item.State {
		case "waiting", "running", "terminated", "unknown":
		default:
			item.State = "unknown"
		}
		item.CurrentReason = approvedStatusReason(item.CurrentReason)
		item.LastTerminationReason = approvedStatusReason(item.LastTerminationReason)
	}
	data, err := json.Marshal(snapshot)
	if err != nil || len(data) > maxStatusBytes {
		return "", errors.New("invalid pod status projection")
	}
	return string(data), nil
}

func approvedStatusReason(reason string) string {
	switch reason {
	case "", "OOMKilled", "Error", "Completed", "CrashLoopBackOff",
		"ImagePullBackOff", "ErrImagePull", "ContainerCannotRun":
		return reason
	default:
		return "Other"
	}
}

func projectDiagnosticLogs(raw string) (string, error) {
	var projected []string
	for _, line := range strings.Split(raw, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		var entry struct {
			Event     string `json:"event"`
			Component string `json:"component"`
		}
		decoder := json.NewDecoder(strings.NewReader(line))
		decoder.DisallowUnknownFields()
		if err := decoder.Decode(&entry); err != nil {
			return "", errors.New("log line has unapproved fields")
		}
		var extra any
		if err := decoder.Decode(&extra); err != io.EOF {
			return "", errors.New("log line has trailing data")
		}
		if entry.Event != "db_auth_failed" && entry.Event != "startup_failed" {
			return "", errors.New("unapproved diagnostic event")
		}
		if entry.Component != "api" && entry.Component != "worker" {
			return "", errors.New("unapproved diagnostic component")
		}
		projected = append(projected,
			"event="+entry.Event+" component="+entry.Component)
	}
	if len(projected) == 0 {
		return "", errors.New("no approved diagnostic records")
	}
	return strings.Join(projected, "\n"), nil
}
```

The `attempt` write happens before the Kubernetes read. If audit storage is unavailable, the server does not perform the read. If the completion write fails, the server withholds the result. A crash between the two records can leave an attempt without a completion; that is an honest trace of uncertainty, not evidence that no read happened. The sink itself must be collected and retained by your deployment platform. Writing to `stderr` alone is not a durable audit system.

The guard uses one `Namespace` field for both the audit record and the dispatcher's policy. There is no second namespace hidden inside the registry to drift out of sync.

Notice that `readErr` never goes back to the MCP client. Kubernetes error messages and rejected raw log lines can contain data we have not approved for the journal. The client receives a generic failure; the audit record says only `failed`. That makes debugging less convenient. In a real service, add a small reviewed error-code vocabulary and private operational telemetry rather than returning raw errors to the model.

The status projection keeps container names and numeric counters, but replaces unfamiliar reason strings with `Other`. Review those remaining fields against your own data policy; this example is not a promise that all Kubernetes metadata is public.

> [!NOTE]
> The filter is intentionally strict. A normal free-text log such as `FATAL: database authentication failed` now fails. That is the point: this chapter does not pretend an arbitrary application log is safe because we removed a few familiar secret patterns.

## Put the guard at the existing server seam

Chapter 8 already made `NewReadOnlyMCPServer` depend on `MCPToolSource`, the two methods it uses: `Definitions` and `Execute`. `Dispatcher` satisfied that interface for the first server. `GuardedMCPSource` satisfies it too, so the server can now call the guarded path without another change to its handler.

In the server executable, after building the registry, construct the guard and pass it to `NewReadOnlyMCPServer`:

```go
guarded := &investigator.GuardedMCPSource{
	Registry: registry, ServerID: "kube-investigator",
	Namespace: *namespace,
	Audit: &investigator.JSONMCPAuditSink{Out: os.Stderr},
}
server, err := investigator.NewReadOnlyMCPServer(guarded)
```

The `ServerID` is a configured label for searching audit records. It is not proof of caller identity. Build your image so the agent launches this server binary from a fixed path, not a path chosen by the model. Avoid logging the MCP request body in a generic HTTP or process logger; it can contain tool arguments and results.

## Test what is allowed to leave

The first test checks the log projector directly. The second checks the real MCP boundary, including the server handler. Both use invented data. Put this in `guarded_mcp_source_test.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type diagnosticLogs struct {
	calls int
	text  string
}

func (f *diagnosticLogs) Open(
	_ context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	f.calls++
	text := f.text
	if text == "" {
		text = `{"event":"db_auth_failed","component":"api"}` + "\n"
	}
	return io.NopCloser(strings.NewReader(text)), nil
}

func TestPodStatusProjectionDropsUnknownReason(t *testing.T) {
	output, err := projectPodStatus(
		`{"phase":"Running","containers":[{"name":"api","state":"waiting","current_reason":"password=secret"}]}`)
	if err != nil || strings.Contains(output, "secret") ||
		!strings.Contains(output, `"current_reason":"Other"`) {
		t.Fatalf("status output=%q err=%v", output, err)
	}
}

func TestDiagnosticLogProjectionRejectsUnknownFields(t *testing.T) {
	good, err := projectDiagnosticLogs(
		`{"event":"db_auth_failed","component":"api"}`)
	if err != nil || good != "event=db_auth_failed component=api" {
		t.Fatalf("projection=%q err=%v", good, err)
	}
	for _, raw := range []string{
		`{"event":"db_auth_failed","component":"api","password":"secret"}`,
		`{"event":"db_auth_failed","component":"api"}` + "\n" +
			`{"event":"other","component":"api"}`,
		"FATAL: password=secret",
	} {
		if output, err := projectDiagnosticLogs(raw); err == nil || output != "" {
			t.Fatalf("unsafe log escaped: %q, err=%v", output, err)
		}
	}
}

func TestGuardedMCPServerReturnsOnlyApprovedLogs(t *testing.T) {
	logs := &diagnosticLogs{}
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: &mcpStatusReader{}},
		GetPodLogsTool{Reader: logs})
	if err != nil {
		t.Fatal(err)
	}
	var audit bytes.Buffer
	guard := &GuardedMCPSource{
		Registry: registry, ServerID: "test-server", Namespace: "checkout",
		Audit: &JSONMCPAuditSink{Out: &audit},
	}
	server, err := NewReadOnlyMCPServer(guard)
	if err != nil {
		t.Fatal(err)
	}
	client := mcp.NewClient(&mcp.Implementation{
		Name: "guard-test", Version: "v0.1.0",
	}, nil)
	clientTransport, serverTransport := mcp.NewInMemoryTransports()
	ctx := context.Background()
	serverSession, err := server.Connect(ctx, serverTransport, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer serverSession.Close()
	clientSession, err := client.Connect(ctx, clientTransport, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer clientSession.Close()

	result, err := clientSession.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_logs",
		Arguments: map[string]any{
			"namespace": "checkout", "pod": "api", "container": "api",
		},
	})
	if err != nil || result.IsError || logs.calls != 1 {
		t.Fatalf("result=%+v err=%v calls=%d", result, err, logs.calls)
	}
	data, err := json.Marshal(result.StructuredContent)
	if err != nil {
		t.Fatal(err)
	}
	var output MCPReadOutput
	if err := json.Unmarshal(data, &output); err != nil {
		t.Fatal(err)
	}
	if output.Text != "event=db_auth_failed component=api" {
		t.Fatalf("unapproved output: %+v", output)
	}
	if strings.Contains(audit.String(), "db_auth_failed") ||
		strings.Contains(audit.String(), "api\"") {
		t.Fatalf("audit contains tool data: %s", audit.String())
	}
	if strings.Count(audit.String(), `"stage"`) != 2 {
		t.Fatalf("expected attempt and completion: %s", audit.String())
	}

	logs.text = `{"event":"db_auth_failed","component":"api","password":"secret"}`
	result, err = clientSession.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_logs",
		Arguments: map[string]any{
			"namespace": "checkout", "pod": "api", "container": "api",
		},
	})
	if err != nil || !result.IsError {
		t.Fatalf("unsafe log was accepted: result=%+v err=%v", result, err)
	}
	encoded, err := json.Marshal(result)
	if err != nil || bytes.Contains(encoded, []byte("secret")) {
		t.Fatalf("secret escaped in MCP error: %s, err=%v", encoded, err)
	}
}

type failingAudit struct{}

func (failingAudit) Record(MCPAuditRecord) error { return errors.New("disk full") }

func TestAuditFailureStopsRead(t *testing.T) {
	logs := &diagnosticLogs{}
	registry, err := NewRegistry(
		GetPodLogsTool{Reader: logs})
	if err != nil {
		t.Fatal(err)
	}
	guard := &GuardedMCPSource{
		Registry: registry, ServerID: "test-server", Namespace: "checkout",
		Audit: failingAudit{},
	}
	_, err = guard.Execute(context.Background(), ToolCall{
		Name: "get_pod_logs",
		Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","container":"api"}`),
	})
	if err == nil || logs.calls != 0 {
		t.Fatalf("read ran without audit: err=%v calls=%d", err, logs.calls)
	}
}

type waitingLogs struct{}

func (waitingLogs) Open(
	ctx context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	<-ctx.Done()
	return nil, ctx.Err()
}

func TestTimedOutReadHasFailedAuditOutcome(t *testing.T) {
	registry, err := NewRegistry(
		GetPodLogsTool{Reader: waitingLogs{}})
	if err != nil {
		t.Fatal(err)
	}
	var audit bytes.Buffer
	guard := &GuardedMCPSource{
		Registry: registry, ServerID: "test-server", Namespace: "checkout",
		Audit: &JSONMCPAuditSink{Out: &audit},
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	_, err = guard.Execute(ctx, ToolCall{
		Name: "get_pod_logs",
		Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","container":"api"}`),
	})
	if err == nil || !strings.Contains(audit.String(), `"outcome":"failed"`) {
		t.Fatalf("timeout not recorded: err=%v audit=%s", err, audit.String())
	}
}
```

Run `go test ./...`. The tests should confirm that unknown log fields never reach the MCP result, the audit sink records only metadata, and an unavailable audit sink prevents a read. Add a case for your own log format before enabling the tool on real data.

## Account for an interrupted read

An MCP request can fail after it leaves the agent. The earlier journal design tells us what is known, but it cannot turn an uncertain network or process failure into certainty:

| What happened | What this implementation records |
| --- | --- |
| The server returns a tool error or times out and the runner remains alive. | A failed tool outcome. The model may see a filtered error on its next decision. |
| The agent process dies after queuing the call but before recording an outcome. | A pending call. On restart, the runner retries the read. |
| The MCP server exits and the session closes. | The existing session is unusable. Reconnect and rediscover tools before continuing the run. |

For `get_pod_status` and `get_pod_logs`, replay may repeat a read, which is acceptable. The observations can differ if the Pod changed between attempts, so do not merge them into one supposed snapshot. There is no automatic reconnect in the code so far. A production worker should make reconnection an explicit control-flow step with a bounded retry policy and a fresh tool-catalog check, rather than looping on every error.

This setup still has one workload identity and one fixed namespace. If you need several human callers or tenants, do not attach their names as extra MCP arguments. The next design problem is an authenticated front door that binds a verified caller to a policy decision, then runs the tool with an appropriately scoped identity. That is a different trust boundary from the local stdio example.
