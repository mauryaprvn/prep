# Authenticating an internal MCP caller

Chapter 10's audit record can name the workload that ran a tool. It cannot name the caller. A remote request changes the question: before reading `checkout/api`, how does the server know which service made the request, and what that service may read?

For this chapter, the caller is another Kubernetes workload, not a human. It sends an audience-bound ServiceAccount token to a private HTTP MCP endpoint. The server asks Kubernetes to review that token, maps the verified ServiceAccount name to an application policy, and only then lets the MCP call reach the guarded tools from Chapter 10.

![Chapter map: bearer token, TokenReview, caller identity, grant](assets/chapter-map-11.svg)

> [!NOTE]
> TokenReview proves the caller identity for this endpoint; the caller grant decides what that identity may request.

This adds two checks to the existing chain. Authentication answers *who presented a valid token for this server?* Authorization answers *may that identity use this tool in this namespace?* The server's own Kubernetes RBAC still limits what the backend can read. An identity string inside a prompt or tool argument answers neither question.

> [!IMPORTANT]
> This is a private Kubernetes-to-Kubernetes example. The [MCP authorization specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) describes OAuth for interoperable HTTP MCP clients. A ServiceAccount bearer-token scheme is not that OAuth flow. Do not advertise this endpoint as a general-purpose OAuth MCP server.

## Review the token, then bind the caller

![The HTTP request is authenticated by TokenReview, bound to a caller policy, then dispatched to the guarded MCP tools](assets/authenticated-mcp-call.svg)

Kubernetes's TokenReview API can validate a bearer token and report the associated username. When you request an audience, check that the response includes it; an authenticated result with an empty audience is not enough for our MCP endpoint ([TokenReview API behavior](https://kubernetes.io/docs/reference/access-authn-authz/authentication/#tokenreview-api)).

The reviewer returns a small application value. It does not return the token, and later code never receives it. Put this in `mcp_caller.go`:

```go
package investigator

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"

	authenticationv1 "k8s.io/api/authentication/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/client-go/kubernetes"
)

type MCPCaller struct {
	Username string
}

type MCPTokenVerifier interface {
	Verify(context.Context, string) (MCPCaller, error)
}

type KubernetesTokenVerifier struct {
	Client   kubernetes.Interface
	Audience string
}

func (v KubernetesTokenVerifier) Verify(
	ctx context.Context, token string,
) (MCPCaller, error) {
	if v.Client == nil || v.Audience == "" || token == "" {
		return MCPCaller{}, errors.New("token reviewer is not configured")
	}
	reviewed, err := v.Client.AuthenticationV1().TokenReviews().Create(
		ctx,
		&authenticationv1.TokenReview{
			Spec: authenticationv1.TokenReviewSpec{
				Token: token, Audiences: []string{v.Audience},
			},
		},
		metav1.CreateOptions{},
	)
	if err != nil {
		return MCPCaller{}, fmt.Errorf("token review failed: %w", err)
	}
	if !reviewed.Status.Authenticated || reviewed.Status.Error != "" ||
		reviewed.Status.User.Username == "" {
		return MCPCaller{}, errors.New("token was not authenticated")
	}
	for _, audience := range reviewed.Status.Audiences {
		if audience == v.Audience {
			return MCPCaller{Username: reviewed.Status.User.Username}, nil
		}
	}
	return MCPCaller{}, errors.New("token has no matching audience")
}

type mcpCallerKey struct{}

func callerFromContext(ctx context.Context) (MCPCaller, bool) {
	caller, ok := ctx.Value(mcpCallerKey{}).(MCPCaller)
	return caller, ok && caller.Username != ""
}

type MCPBearerHTTP struct {
	Verifier MCPTokenVerifier
	Next     http.Handler
}

func (h MCPBearerHTTP) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if h.Verifier == nil || h.Next == nil {
		http.Error(w, "server not configured", http.StatusServiceUnavailable)
		return
	}
	headers := r.Header.Values("Authorization")
	if len(headers) != 1 {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	scheme, token, ok := strings.Cut(headers[0], " ")
	if !ok || !strings.EqualFold(scheme, "Bearer") ||
		token == "" || strings.ContainsAny(token, " \t\r\n,") {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	caller, err := h.Verifier.Verify(r.Context(), token)
	if err != nil {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	ctx := context.WithValue(r.Context(), mcpCallerKey{}, caller)
	h.Next.ServeHTTP(w, r.WithContext(ctx))
}
```

The HTTP error is deliberately bland. A caller should not learn whether a token was expired, had the wrong audience, or named a disabled account. Keep those details in private operational telemetry, without recording the bearer token.

The server's Kubernetes identity needs permission to create `tokenreviews.authentication.k8s.io`. That is a separate cluster-scoped privilege from reading `pods/log`; grant it only to the verifier workload and review whether the verifier and tool server should share an identity. The caller's token must be issued for the endpoint's chosen audience, not copied from the default token used to call the Kubernetes API.

## Check the requested operation against the verified caller

The guarded source from Chapter 10 accepts a `ToolCall`. We can put a policy wrapper in front of it. The policy uses the username returned by TokenReview, never a `user` field from the model. For this exercise, one approved ServiceAccount can use the two reads in `checkout`; every other identity fails closed.

Put this in `authorized_mcp_source.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"errors"
)

type CallerGrant struct {
	Namespace string
	Tools     map[string]bool
}

type AuthorizedMCPSource struct {
	Next   MCPToolSource
	Grants map[string]CallerGrant
}

func (a *AuthorizedMCPSource) Definitions() []ToolDefinition {
	if a == nil || a.Next == nil {
		return nil
	}
	return a.Next.Definitions()
}

func (a *AuthorizedMCPSource) Execute(
	ctx context.Context, call ToolCall,
) (ToolResult, error) {
	caller, ok := callerFromContext(ctx)
	if !ok || a == nil || a.Next == nil {
		return ToolResult{}, errors.New("caller is not authenticated")
	}
	grant, ok := a.Grants[caller.Username]
	if !ok || !grant.Tools[call.Name] {
		return ToolResult{}, errors.New("caller is not allowed to use this tool")
	}
	var args struct {
		Namespace string `json:"namespace"`
	}
	if err := json.Unmarshal(call.Arguments, &args); err != nil ||
		args.Namespace == "" || args.Namespace != grant.Namespace {
		return ToolResult{}, errors.New("caller is not allowed in this namespace")
	}
	return a.Next.Execute(ctx, call)
}
```

There are now two independent namespace checks: this caller's grant and the dispatcher's fixed policy. The backend ServiceAccount RBAC is the final ceiling. If its Role can read only `checkout`, a bug in the application grant cannot open `payments`.

For audit attribution, add `Caller string `json:"caller,omitempty"`` to `MCPAuditRecord` in Chapter 10's `guarded_mcp_source.go`. After building `base` in `GuardedMCPSource.Execute`, set it only from `callerFromContext(ctx)`. The local stdio server will leave it empty; this HTTP path supplies the verified value. Do not copy a caller name from `ToolCall.Arguments`.

## Put authentication around every HTTP request

The Go SDK's streamable HTTP handler can run without stored MCP sessions. For this simple tool server, stateless mode makes the identity check happen on every request rather than relying on an identity attached to an earlier session. The SDK handles MCP framing; the outer HTTP wrapper handles the bearer token.

```go
guarded := &investigator.GuardedMCPSource{
    Registry: registry, ServerID: "kube-investigator",
    Namespace: "checkout", Audit: audit,
}
authorized := &investigator.AuthorizedMCPSource{
    Next: guarded,
    Grants: map[string]investigator.CallerGrant{
        "system:serviceaccount:operators:triage-agent": {
            Namespace: "checkout",
            Tools: map[string]bool{
                "get_pod_status": true, "get_pod_logs": true,
            },
        },
    },
}
server, err := investigator.NewReadOnlyMCPServer(authorized)
if err != nil {
    return err
}
mcpHandler := mcp.NewStreamableHTTPHandler(
    func(*http.Request) *mcp.Server { return server },
    &mcp.StreamableHTTPOptions{Stateless: true, JSONResponse: true},
)
handler := investigator.MCPBearerHTTP{
    Verifier: investigator.KubernetesTokenVerifier{
        Client: client, Audience: "https://investigator.example.internal/mcp",
    },
    Next: mcpHandler,
}
```

This is wiring inside a function with `registry`, `audit`, and `client` already constructed; import `net/http` and the MCP SDK. Serve `handler` only on a private TLS endpoint with a fixed URL and a bounded HTTP server configuration. TokenReview authenticates a Kubernetes service identity, not a human user. It also does not prove that a request came from a particular Pod after a bearer token has been stolen.

> [!CAUTION]
> A remote MCP deployment needs more than this code: TLS termination, network restrictions, request-size limits, rate limits, and an explicit token-issuance path. For arbitrary desktop clients or human sign-in, implement the MCP OAuth resource-server requirements instead of stretching this private ServiceAccount pattern.

## Test the identity boundary without issuing real tokens

First test the HTTP wrapper with a fake verifier. Then test the policy source using a context that contains the verified caller, and confirm an untrusted JSON field cannot change the policy decision. Put this in `mcp_caller_test.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	authenticationv1 "k8s.io/api/authentication/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/client-go/kubernetes/fake"
	ktesting "k8s.io/client-go/testing"
)

type testTokenVerifier struct{}

func TestTokenReviewRequiresMatchingAudience(t *testing.T) {
	client := fake.NewSimpleClientset()
	responseAudience := "wrong-audience"
	client.PrependReactor("create", "tokenreviews",
		func(action ktesting.Action) (bool, runtime.Object, error) {
			submitted := action.(ktesting.CreateAction).GetObject().(*authenticationv1.TokenReview)
			if submitted.Spec.Token != "test-token" ||
				len(submitted.Spec.Audiences) != 1 ||
				submitted.Spec.Audiences[0] != "investigator-mcp" {
				t.Fatal("review did not request the intended audience")
			}
			return true, &authenticationv1.TokenReview{
				Status: authenticationv1.TokenReviewStatus{
					Authenticated: true,
					Audiences:     []string{responseAudience},
					User:          authenticationv1.UserInfo{Username: "system:serviceaccount:operators:triage-agent"},
				},
			}, nil
		})
	verifier := KubernetesTokenVerifier{
		Client: client, Audience: "investigator-mcp",
	}
	if _, err := verifier.Verify(context.Background(), "test-token"); err == nil {
		t.Fatal("wrong audience was accepted")
	}
	responseAudience = "investigator-mcp"
	caller, err := verifier.Verify(context.Background(), "test-token")
	if err != nil || caller.Username == "" {
		t.Fatalf("matching audience failed: caller=%+v err=%v", caller, err)
	}
}

func (testTokenVerifier) Verify(
	_ context.Context, token string,
) (MCPCaller, error) {
	if token != "test-token" {
		return MCPCaller{}, errors.New("invalid token")
	}
	return MCPCaller{Username: "system:serviceaccount:operators:triage-agent"}, nil
}

func TestBearerWrapperBindsVerifiedCaller(t *testing.T) {
	called := false
	handler := MCPBearerHTTP{
		Verifier: testTokenVerifier{},
		Next: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			caller, ok := callerFromContext(r.Context())
			if !ok || caller.Username !=
				"system:serviceaccount:operators:triage-agent" {
				t.Fatal("verified caller missing")
			}
			called = true
			w.WriteHeader(http.StatusNoContent)
		}),
	}
	for _, header := range []string{"", "Bearer wrong", "Basic test-token"} {
		request := httptest.NewRequest(http.MethodPost, "/mcp", nil)
		if header != "" {
			request.Header.Set("Authorization", header)
		}
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, request)
		if response.Code != http.StatusUnauthorized || called {
			t.Fatalf("header %q passed: %d", header, response.Code)
		}
	}
	request := httptest.NewRequest(http.MethodPost, "/mcp", nil)
	request.Header.Set("Authorization", "Bearer test-token")
	response := httptest.NewRecorder()
	handler.ServeHTTP(response, request)
	if response.Code != http.StatusNoContent || !called {
		t.Fatalf("verified caller was denied: %d", response.Code)
	}
}

type recordingSource struct{ calls int }

func (*recordingSource) Definitions() []ToolDefinition { return nil }
func (s *recordingSource) Execute(
	_ context.Context, _ ToolCall,
) (ToolResult, error) {
	s.calls++
	return ToolResult{Source: "test", Text: "ok"}, nil
}

func TestCallerPolicyIgnoresClaimedUserInArguments(t *testing.T) {
	next := &recordingSource{}
	source := &AuthorizedMCPSource{
		Next: next,
		Grants: map[string]CallerGrant{
			"system:serviceaccount:operators:triage-agent": {
				Namespace: "checkout",
				Tools:     map[string]bool{"get_pod_status": true},
			},
		},
	}
	ctx := context.WithValue(context.Background(), mcpCallerKey{},
		MCPCaller{Username: "system:serviceaccount:operators:triage-agent"})
	_, err := source.Execute(ctx, ToolCall{
		Name: "get_pod_status",
		Arguments: json.RawMessage(
			`{"namespace":"payments","pod":"api","user":"triage-agent"}`),
	})
	if err == nil || next.calls != 0 {
		t.Fatal("caller-controlled arguments bypassed policy")
	}
	_, err = source.Execute(ctx, ToolCall{
		Name:      "get_pod_status",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	})
	if err != nil || next.calls != 1 {
		t.Fatalf("approved read failed: %v", err)
	}
	_, err = source.Execute(context.Background(), ToolCall{
		Name:      "get_pod_status",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	})
	if err == nil || !strings.Contains(err.Error(), "not authenticated") {
		t.Fatalf("missing identity was accepted: %v", err)
	}
}

type testBearerTransport struct{ handler http.Handler }

func (t testBearerTransport) RoundTrip(
	request *http.Request,
) (*http.Response, error) {
	copy := request.Clone(request.Context())
	copy.Header = request.Header.Clone()
	copy.Header.Set("Authorization", "Bearer test-token")
	response := httptest.NewRecorder()
	t.handler.ServeHTTP(response, copy)
	return response.Result(), nil
}

func TestVerifiedCallerReachesMCPToolHandler(t *testing.T) {
	status := &mcpStatusReader{}
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: status},
		GetPodLogsTool{Reader: &mcpLogReader{}})
	if err != nil {
		t.Fatal(err)
	}
	var audit bytes.Buffer
	guarded := &GuardedMCPSource{
		Registry: registry, ServerID: "test-server", Namespace: "checkout",
		Audit: &JSONMCPAuditSink{Out: &audit},
	}
	authorized := &AuthorizedMCPSource{
		Next: guarded,
		Grants: map[string]CallerGrant{
			"system:serviceaccount:operators:triage-agent": {
				Namespace: "checkout",
				Tools:     map[string]bool{"get_pod_status": true},
			},
		},
	}
	server, err := NewReadOnlyMCPServer(authorized)
	if err != nil {
		t.Fatal(err)
	}
	mcpHandler := mcp.NewStreamableHTTPHandler(
		func(*http.Request) *mcp.Server { return server },
		&mcp.StreamableHTTPOptions{Stateless: true, JSONResponse: true},
	)
	handler := MCPBearerHTTP{
		Verifier: testTokenVerifier{}, Next: mcpHandler,
	}
	client := mcp.NewClient(&mcp.Implementation{
		Name: "caller-test", Version: "v0.1.0",
	}, nil)
	session, err := client.Connect(context.Background(),
		&mcp.StreamableClientTransport{
			Endpoint: "http://mcp.test/mcp",
			HTTPClient: &http.Client{Transport: testBearerTransport{
				handler: handler,
			}},
			DisableStandaloneSSE: true,
		}, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer session.Close()
	result, err := session.CallTool(context.Background(),
		&mcp.CallToolParams{
			Name: "get_pod_status",
			Arguments: map[string]any{
				"namespace": "checkout", "pod": "api",
			},
		})
	if err != nil || result.IsError || status.calls != 1 ||
		!strings.Contains(audit.String(),
			"system:serviceaccount:operators:triage-agent") {
		t.Fatalf("call=%+v err=%v reads=%d audit=%s",
			result, err, status.calls, audit.String())
	}
}
```

The TokenReview test uses a fake client; the HTTP test goes through the SDK transport in memory and checks that the verified caller reaches the tool handler and audit record. Neither tests a real API server or OAuth provider. Add an integration test against a controlled cluster, including a genuinely issued token for the wrong audience. Keep that test separate from this fast suite. The invariant here is visible already: the caller comes from an authenticated request context; the model cannot promote its own JSON into authority.
