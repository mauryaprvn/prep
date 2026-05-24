# Tool Use And Function Calling

A walkthrough of giving an LLM hands — letting it call typed functions in your Go code — built one beat at a time. Each beat does one thing, then stops, ready for the next move.

## An LLM Is A Process That Plans Calls Into Yours

Imagine an LLM is connected to your Go process by standard input and output. You send it bytes; it sends bytes back. What is it actually doing?

The honest answer is uncomfortable: not very much, *mechanically*. It is consuming a sequence of tokens, predicting the next ones, and stopping. That's the loop. Everything you call "reasoning," "tool use," or "agent" is built on top of that single primitive — token-in, token-out.

So when somebody says "let the LLM call my function," they cannot mean what it sounds like. The model is not going to reach into your address space. It does not have a file descriptor. It will never execute a single line of Go.

What it can do is *emit*, in its output stream, a structured block of text — usually JSON — that names a function and supplies arguments. Something like:

```json
{
  "type": "tool_use",
  "name": "get_pod",
  "input": {"namespace": "payments", "name": "checkout-7f"}
}
```

That block is not a function call. It is a *proposal*. The thing that turns it into an actual call lives entirely on your side of the wire.

> The model decided to call `get_pod`. It did not execute `get_pod` — your dispatcher did. The model just chose.

That gap — between *the model proposing a call* and *your runtime making it* — is the single most important idea in this whole topic, and it never goes away. It just changes costume. As we add parallelism, error handling, retries, and observability, the recurring move will be to ask: *which side of that gap am I on right now?*

## The Four-Component Frame

Hold this frame from the start, because real systems break exactly where these four components get fused:

- **The planner.** The LLM. It reads a prompt, reads tool schemas, and emits either prose for the user or a structured tool-call request. It chooses what to call and with what arguments. That is *all* it does.
- **The dispatcher.** Your runtime — a Go process, in our case. Given a tool-call request from the planner, it looks up the matching handler, validates the arguments, invokes the handler, and produces a result. The dispatcher is your code, under your control, with your rules.
- **The tool surface.** The set of typed functions the planner is allowed to invoke. Each tool has a name, a JSON Schema for its arguments, a natural-language description, and a Go handler behind it. The schema and description are the contract the model reads.
- **The loop controller.** The thing that decides when this whole conversation between planner and dispatcher *stops*. Max iterations. Token budget. Repeated-call detection. Human-in-the-loop gates. Kill switch. Without a loop controller you have an agent; with one you have a *bounded* agent.

Every later beat sits inside that frame. When we look at parallel tool calls, we are asking what the planner emits, what the dispatcher does with it, and what the loop controller bounds. When we look at confirmation, we are asking which actions the dispatcher must *not* run without a separate principal's approval. When we look at observability, we are asking how each component's decisions get recorded as spans.

In one line:

```text
planner proposes  ->  dispatcher executes  ->  loop controller bounds  ->  tool surface defines what's even possible
```

That sentence is the whole document, compressed.

## The Agent Loop Is The Whole Game

Before we add a single feature, look at the loop. Every tool-using agent in existence — your kubectl helper, Claude Code, Cursor, a billing-ops bot — is some variant of this:

```text
1. Build a system prompt and a tool catalog.
2. Append the user's message to the message history.
3. Send (system, tools, messages) to the model.
4. Receive the model's response.
5. If the response contains no tool calls -> return its text to the user. Stop.
6. If it contains one or more tool_use blocks:
     a. For each call, look up the handler in the dispatcher.
     b. Validate the JSON arguments against the schema.
     c. Run the handler, collect the result (success or error).
     d. Wrap each result as a tool_result block referencing tool_use_id.
7. Append (assistant tool_use turn) and (user tool_result turn) to history.
8. Apply loop control: increment iteration, check budgets, detect repeats.
9. Go to step 3.
```

That's it. Every "agent framework" is decorating that loop with conveniences. Strip them away and the same nine steps remain.

Notice what each side owns:

| Step | Owned by | What it produces |
| --- | --- | --- |
| 1, 2 | Your code | Initial prompt and history |
| 3 | Your code calling the provider | A network request |
| 4 | The LLM provider | A completion containing prose, tool_use blocks, or both |
| 5 | Your code | The terminating decision for *this* turn |
| 6a–6d | Your dispatcher | Real-world effects (or simulated ones in dry-run) |
| 7, 8 | Your code | History bookkeeping and bounds |

The planner never appears in steps 6–8. The dispatcher never appears in step 4. They take turns. They do not share state. The only thing that crosses the wire between them is the message history.

> The model and your code are not the same process and they never share memory. Every fact the model has about your world arrived as a token in some message.

Two things follow:

- If you want the model to know about something, *put it in a message*. There is no other channel.
- If you want to know what the model did, look at the messages. There is no hidden state to inspect.

Now: how do you describe a tool to the model so it knows when to use it?

## A Tool Description Is Prompt Engineering

Here is the actual shape of a tool definition that a modern model — Claude, GPT-4-class models, Gemini, open-source models tuned for tool use — consumes:

```json
{
  "name": "get_pod",
  "description": "Fetch the current status of a single pod in a Kubernetes namespace. Returns the pod's phase, container statuses, and the last termination reason if any container has restarted. Use this when the user asks about a specific pod by name. Do not use this to list pods in a namespace — use list_pods for that.",
  "input_schema": {
    "type": "object",
    "properties": {
      "namespace": {
        "type": "string",
        "description": "The Kubernetes namespace the pod lives in. Required. Lowercase DNS label."
      },
      "name": {
        "type": "string",
        "description": "The exact name of the pod. Required. Get it from a previous list_pods call if you do not know it."
      }
    },
    "required": ["namespace", "name"]
  }
}
```

Read that carefully. There are two completely different artifacts in that object, and they do different jobs:

| Artifact | Audience | What it does |
| --- | --- | --- |
| `input_schema` | The dispatcher's validator | Decides whether a proposed call is structurally valid before it ever runs |
| `description` (top-level and per-field) | The planner | Decides whether the model picks this tool and what arguments it picks |

The schema gives you safety. The description gives you behavior. Both are *contract*, but they are read by different consumers.

A common mistake is to write a great schema with a terse description ("Gets a pod.") and then complain that the model uses the tool wrong. The schema told the model *what was structurally legal*. The description was supposed to tell it *when this was the right move and when it wasn't*. If the description is one line, the model is improvising on the rest.

The descriptions are not documentation. They are *prompt*. Every word in them is conditioning the planner's next decision.

> A tool description is prompt engineering with a JSON Schema attached. Treat the natural language with the same care you treat the rest of the system prompt.

A useful checklist for any tool's description:

- What does this tool do, in one sentence?
- When *should* the model call it?
- When should the model *not* call it, even if it looks tempting?
- What does the return value look like, briefly, so the model knows what to do next?
- What are the gotchas — required preconditions, side effects, idempotency?

Skip any of those and the model fills in the blank with a guess.

The staff-level question is:

> What can the model possibly learn about this tool from what I gave it, and what is it inferring from priors it learned in pre-training?

If the answer is "mostly the latter," you have an evaluation problem waiting to happen.

## Narrow Tools Beat Omnitools

The first tool everyone is tempted to ship looks like this:

```json
{
  "name": "run_kubectl",
  "description": "Run a kubectl command. Pass the args as a string.",
  "input_schema": {
    "type": "object",
    "properties": {
      "args": {"type": "string"}
    },
    "required": ["args"]
  }
}
```

It looks elegant. One tool. Infinite power. The model is smart, it knows kubectl, what could go wrong?

Almost everything. That shape is the same antipattern as "one HTTP endpoint that accepts a JSON document and decides what to do with it." It surrenders the most valuable property the tool system has: the schema. With `args: string`, the dispatcher has no idea whether the model is asking to read a pod, delete a namespace, exec into a container, or open a port-forward. It cannot route, it cannot scope, it cannot rate-limit, it cannot audit. It can only `exec` a string.

Compare:

| Property | `run_kubectl(args)` | `get_pod(namespace, name)` |
| --- | --- | --- |
| Argument validation | Cannot — args is opaque | JSON Schema enforces shape |
| Per-action authorization | "Did you say `delete`?" string-matching, badly | One tool = one policy decision |
| Audit | "ran kubectl X" — what did X mean? | "called get_pod on (ns, name)" |
| Per-action rate limit | No structural handle | Trivial — rate-limit by tool name |
| Dry-run / confirmation | Have to guess from the string | Read tools auto-allowed; write tools gated |
| Errors | Whatever kubectl prints, raw | Translated into typed model-friendly messages |
| Schema-level help to the model | Zero | Per-field descriptions, enums, formats |

The lesson is the one every API designer eventually learns about RPC: *narrow, named, typed operations beat one opaque operation that does everything.* Tool use just brings the same lesson back with a different audience for the names.

A useful starting tool surface for a Kubernetes triage agent might be:

```text
get_pod(namespace, name)             -> read
get_pod_logs(namespace, name, tail)  -> read
list_pods(namespace, label_selector) -> read
list_events(namespace, since)        -> read
describe_node(name)                  -> read
restart_pod(namespace, name)         -> write, confirmed
scale_deployment(...)                -> write, confirmed
```

Seven tools. Each one has a single job. The first five are read-only and can run freely; the last two need a confirmation gate.

> Tool surfaces are APIs for non-deterministic callers. Design them with the discipline of an external API, not the convenience of an internal helper.

Then, if the model needs to do something none of those tools cover, you can see that gap in your traces and add the tool deliberately — instead of letting the model improvise on a string.

## A Worked Example In Go

Let's pin everything down in concrete code. We will build a small k8s triage agent: `get_pod`, `get_pod_logs`, `list_events`. The point is not the SDK calls — those vary by provider — but the *shape* of the pieces.

First, the tool surface, as Go types:

```go
// illustrative: this is the dispatcher's view of a tool.

type Tool struct {
    Name        string
    Description string
    Schema      json.RawMessage
    Handler     Handler
}

type Handler func(ctx context.Context, raw json.RawMessage) (any, error)

type ToolUse struct {
    ID    string          `json:"id"`
    Name  string          `json:"name"`
    Input json.RawMessage `json:"input"`
}

type ToolResult struct {
    ToolUseID string `json:"tool_use_id"`
    Content   string `json:"content"`
    IsError   bool   `json:"is_error"`
}
```

Now `get_pod`:

```go
type GetPodArgs struct {
    Namespace string `json:"namespace"`
    Name      string `json:"name"`
}

var getPodSchema = json.RawMessage(`{
  "type": "object",
  "properties": {
    "namespace": {"type": "string", "description": "Lowercase DNS label. Required."},
    "name":      {"type": "string", "description": "Exact pod name. Required."}
  },
  "required": ["namespace", "name"]
}`)

func getPod(ctx context.Context, raw json.RawMessage) (any, error) {
    var args GetPodArgs
    if err := json.Unmarshal(raw, &args); err != nil {
        return nil, fmt.Errorf("invalid arguments: %w", err)
    }
    pod, err := k8sClient.CoreV1().Pods(args.Namespace).
        Get(ctx, args.Name, metav1.GetOptions{})
    if err != nil {
        return nil, err
    }
    return map[string]any{
        "phase":          pod.Status.Phase,
        "node":           pod.Spec.NodeName,
        "containers":     summarizeContainers(pod),
        "restart_count":  totalRestarts(pod),
        "last_terminated": lastTermination(pod),
    }, nil
}
```

Notice what the handler returns: not the full Pod object, but a *summarized* shape with the fields the model is likely to use. That distinction matters and we will come back to it in the payload-size beat.

The dispatcher is just a map from name to handler, plus validation:

```go
type Dispatcher struct {
    tools map[string]Tool
}

func (d *Dispatcher) Register(t Tool) {
    d.tools[t.Name] = t
}

func (d *Dispatcher) Schemas() []map[string]any {
    out := make([]map[string]any, 0, len(d.tools))
    for _, t := range d.tools {
        out = append(out, map[string]any{
            "name":         t.Name,
            "description":  t.Description,
            "input_schema": t.Schema,
        })
    }
    return out
}

func (d *Dispatcher) Run(ctx context.Context, call ToolUse) ToolResult {
    t, ok := d.tools[call.Name]
    if !ok {
        return ToolResult{
            ToolUseID: call.ID,
            IsError:   true,
            Content:   fmt.Sprintf("unknown tool %q. available: %s", call.Name, d.names()),
        }
    }
    result, err := t.Handler(ctx, call.Input)
    if err != nil {
        return ToolResult{
            ToolUseID: call.ID,
            IsError:   true,
            Content:   err.Error(),
        }
    }
    body, _ := json.Marshal(result)
    return ToolResult{ToolUseID: call.ID, Content: string(body)}
}

func (d *Dispatcher) names() string {
    names := make([]string, 0, len(d.tools))
    for n := range d.tools {
        names = append(names, n)
    }
    sort.Strings(names)
    return strings.Join(names, ", ")
}
```

The loop, finally:

```go
func RunAgent(ctx context.Context, user string, d *Dispatcher) (string, error) {
    messages := []Message{
        {Role: "user", Content: user},
    }
    for iter := 0; iter < 10; iter++ {
        resp, err := llm.Create(ctx, CreateRequest{ // illustrative
            System:   systemPrompt,
            Tools:    d.Schemas(),
            Messages: messages,
        })
        if err != nil {
            return "", err
        }
        messages = append(messages, Message{Role: "assistant", Content: resp.Content})

        calls := extractToolUses(resp.Content)
        if len(calls) == 0 {
            return extractText(resp.Content), nil
        }
        results := make([]ToolResult, len(calls))
        for i, c := range calls {
            results[i] = d.Run(ctx, c)
        }
        messages = append(messages, Message{Role: "user", Content: encodeToolResults(results)})
    }
    return "", errors.New("agent did not converge within iteration budget")
}
```

That is the whole shape. Three handlers, one dispatcher, one loop. Everything else — parallelism, retries, confirmation, tracing — is a decoration on top of that.

The staff review move is to ask:

> If I drew the four-component frame on the whiteboard right now, could I point at the planner, the dispatcher, the tool surface, and the loop controller in this code? And would I disagree with where any of them lives?

If you can't, the pieces have collapsed into each other and the code will be hard to evolve.

## Read Tools Are Free, Write Tools Are Dangerous

Now: those three k8s tools were all reads. Add `restart_pod` and the whole risk model changes.

A read tool can be called speculatively. The model can probe — "let me check the pod, then the logs, then the events" — and the worst that happens is wasted compute. The user sees more data than they needed.

A write tool cannot be called speculatively. If the model decides to "explore" by calling `restart_pod` to "see what happens," the user finds out about a production restart from the model's apology.

The split runs through every tool surface anybody ships:

| Tool category | Side effects | Confirmation needed | Idempotent | Reversible |
| --- | --- | --- | --- | --- |
| Read (`get_pod`, `list_events`) | None | No | Yes | Trivially |
| Search / retrieve | Index reads | No | Yes | Trivially |
| Compute / transform | None | No | Yes | Trivially |
| Mutating, idempotent (`set_replicas(name, 3)`) | Real | Yes | Yes (same args = same end state) | Sometimes |
| Mutating, non-idempotent (`send_email`, `charge_card`) | Real | Yes | No without idempotency key | No |
| Destructive (`delete_pod`, `drop_table`) | Severe | Yes, with extra friction | No | No |

A model that just emitted `delete_pod(namespace=prod, name=checkout-7f)` has *proposed* the destruction. Your dispatcher decides whether it actually destroys.

The pattern that holds up under production scrutiny is **the model proposes, a human approves**:

```text
1. Model emits tool_use for a write tool.
2. Dispatcher recognizes the tool is in the confirmation set.
3. Dispatcher does NOT execute. It returns a tool_result that says:
     "pending_confirmation: action=restart_pod, args={...}, token=abc123"
4. Model relays a summary of the pending action back to the user
   (or the controller surfaces it directly).
5. Human approves or rejects in a separate channel.
6. On approval, the dispatcher executes and feeds the real result back.
```

Mechanically, here is the gate:

```go
type WritePolicy int

const (
    ReadOnly WritePolicy = iota
    Confirm
    Destructive
)

func (d *Dispatcher) RunGuarded(ctx context.Context, call ToolUse, approvals ApprovalSet) ToolResult {
    t := d.tools[call.Name]
    switch t.Policy {
    case ReadOnly:
        return d.Run(ctx, call)
    case Confirm, Destructive:
        if !approvals.Has(call.ID) {
            return ToolResult{
                ToolUseID: call.ID,
                IsError:   false,
                Content:   fmt.Sprintf(`{"status":"pending_confirmation","tool":%q,"args":%s}`, call.Name, call.Input),
            }
        }
        return d.Run(ctx, call)
    }
    return ToolResult{ToolUseID: call.ID, IsError: true, Content: "unknown policy"}
}
```

What that gate proves: a successful tool call against a write tool means the *human* approved it. It says nothing about whether the model thought it was a good idea — the model's role was to *propose*, not to *execute*.

> A successful tool call proves the model emitted a well-formed call against your schema. It says nothing about whether the call was a good idea. The dispatcher's policy is what turns a proposal into an action.

Idempotency is the partner discipline. If your write tool is `restart_pod(namespace, name)`, the model retrying — because of a timeout, because the conversation rewound, because of a network blip — should produce the same end state, not a second restart that paged the on-call. Tools that aren't naturally idempotent (sending mail, charging cards, posting to Slack) need an *idempotency key* on the tool input, just like any other API surface:

```go
type SendEmailArgs struct {
    To             string `json:"to"`
    Subject        string `json:"subject"`
    Body           string `json:"body"`
    IdempotencyKey string `json:"idempotency_key"`
}
```

The model fills in the idempotency key once. The dispatcher deduplicates by it. A retried call is a no-op with the original result.

The staff-level question:

> If the model called this tool three times in a row by accident, what is the worst thing that would happen?

If the answer is "nothing, it's idempotent," you're fine. If the answer is "three production restarts," you are missing either the gate, the idempotency key, or both.

## Parallel Tool Calls Are The Real Latency Lever

Most modern tool-using models do not emit one tool call per turn. They emit *several*, in parallel, in a single response. Claude's `tool_use` content blocks are designed for this. OpenAI's `tool_calls` array is too. The planner has decided "to answer this question I need pod status AND recent events AND last 200 lines of logs," and it emits all three calls together.

Why this matters: each round-trip to the model is hundreds of milliseconds at minimum, often a second or more. If the model has to call your three tools *sequentially* — one tool per turn, one turn per round-trip — the agent takes 3-6 seconds just on round-trips. If it can call them in parallel in a single turn, the round-trip is one.

> Parallel tool calls are the single biggest latency lever in tool-heavy agents. Sequential round-tripping is what makes naive agents feel slow.

The dispatcher's job, given several `tool_use` blocks in one assistant turn, is to fan them out:

```go
func (d *Dispatcher) RunBatch(ctx context.Context, calls []ToolUse) []ToolResult {
    results := make([]ToolResult, len(calls))
    var wg sync.WaitGroup
    for i, c := range calls {
        wg.Add(1)
        go func(i int, c ToolUse) {
            defer wg.Done()
            results[i] = d.Run(ctx, c)
        }(i, c)
    }
    wg.Wait()
    return results
}
```

Two details that look minor and are not:

- **Ordered result assembly.** The provider expects the `tool_result` blocks in the *same order* as the `tool_use` blocks, each one keyed to the matching `tool_use_id`. The goroutine pattern above preserves the index. A naive channel-collect would shuffle them.
- **Per-call timeouts.** A single slow handler should not stall the whole batch. Each handler runs under a `context.WithTimeout` derived from the batch context.

A more honest version, with per-call timeouts and panic recovery:

```go
func (d *Dispatcher) RunBatch(ctx context.Context, calls []ToolUse) []ToolResult {
    results := make([]ToolResult, len(calls))
    var wg sync.WaitGroup
    for i, c := range calls {
        wg.Add(1)
        go func(i int, c ToolUse) {
            defer wg.Done()
            defer func() {
                if r := recover(); r != nil {
                    results[i] = ToolResult{
                        ToolUseID: c.ID,
                        IsError:   true,
                        Content:   fmt.Sprintf("internal panic: %v", r),
                    }
                }
            }()
            cctx, cancel := context.WithTimeout(ctx, d.tools[c.Name].Timeout)
            defer cancel()
            results[i] = d.Run(cctx, c)
        }(i, c)
    }
    wg.Wait()
    return results
}
```

The batch is bounded. Each call has its own deadline. A panic in one handler does not nuke the agent.

Now, a subtlety the model is *not* aware of: parallel tool calls only make sense when the calls are *independent*. If the planner emits `get_pod` and then `get_pod_logs(pod_name=<the_one_we_just_found>)`, those are sequentially dependent — the second needs the result of the first. The planner generally figures this out and emits the dependent call on a later turn. But it can be tempted to guess, which means it can emit a parallel batch with a plausible-but-wrong argument. The dispatcher cannot rescue that; it shows up as a confidently wrong call. That's a prompting and tool-description problem, not a parallelism problem.

The staff-level question:

> Of the tool calls the planner emits in a typical session, which ones can safely run in parallel and which ones depend on each other? Does my dispatcher reward the safe ones with concurrency?

If your dispatcher is sequential by default, you have left the biggest perf win in the box.

## Errors Come Back As Tool Results, Not Exceptions

A handler that returns an error is not a failure of the agent. It is a *fact about the world* the planner needs to know.

The naive Go reflex is to bubble errors up:

```go
result, err := t.Handler(ctx, call.Input)
if err != nil {
    return err // and the whole agent crashes
}
```

That is wrong for an agent. The agent's contract with the model is "every tool call gets a result." A handler error becomes a `tool_result` block with `is_error: true` and a *useful* message in `content`. The planner reads it, often recovers, and tries again with corrected arguments.

What "useful" means matters. Here is the spread:

| Error message returned to the model | What the model can do with it |
| --- | --- |
| `panic: runtime error: index out of range [3] with length 2` | Almost nothing. It might apologize. |
| `Internal error` | Almost nothing. |
| `Namespace 'paymentz' not found.` | Marginally helpful. The model might re-spell. |
| `Namespace 'paymentz' not found. Available namespaces in this cluster: payments, billing, observability. Did you mean 'payments'?` | Strongly helpful. The model retries with the correct namespace. |
| `Pod 'checkout-7f' not found in namespace 'payments'. Pods in this namespace whose names start with 'checkout-': checkout-7f3a2, checkout-7f9c1. Pass the full name.` | Excellent. The model retries with one of the listed pods. |

Read the last one. It tells the model: what failed, what the constraint is, and *what to try instead*. That is prompt engineering disguised as an error message.

> The error message is prompt. The model recovers from useful errors. It hangs on raw stack traces.

A pattern that holds up:

```go
func getPod(ctx context.Context, raw json.RawMessage) (any, error) {
    var args GetPodArgs
    if err := json.Unmarshal(raw, &args); err != nil {
        return nil, fmt.Errorf("arguments did not match schema: %v. Expected: {\"namespace\": string, \"name\": string}.", err)
    }
    pod, err := k8sClient.CoreV1().Pods(args.Namespace).Get(ctx, args.Name, metav1.GetOptions{})
    if k8serrors.IsNotFound(err) {
        // Help the model fix itself.
        available, lerr := listPodPrefixes(ctx, args.Namespace, args.Name)
        if lerr == nil && len(available) > 0 {
            return nil, fmt.Errorf("pod %q not found in namespace %q. Pods with similar names: %s. Pass the exact name.", args.Name, args.Namespace, strings.Join(available, ", "))
        }
        return nil, fmt.Errorf("pod %q not found in namespace %q. Use list_pods to discover available pods.", args.Name, args.Namespace)
    }
    if k8serrors.IsForbidden(err) {
        return nil, fmt.Errorf("forbidden: this agent's role cannot read pods in namespace %q. Tell the user to grant pod-reader on that namespace.", args.Namespace)
    }
    if err != nil {
        return nil, fmt.Errorf("unexpected error reading pod: %v. The cluster may be unreachable.", err)
    }
    return summarizePod(pod), nil
}
```

Each error branch:

- Tells the planner what is wrong, in plain language.
- Suggests the next move (which other tool to call, what argument to fix).
- Does not leak internal stack frames, file paths, or memory addresses.
- Does not hide the failure behind a generic message.

There is a real security and privacy edge here too: tool error content goes back to the planner as text, and providers may log it. Don't put database connection strings, API keys, or internal hostnames in error bodies. The error is *user-facing in spirit*, even when it isn't displayed directly.

What this whole beat proves: handlers fail *in band*, the planner sees the failure as a fact, and your loop keeps running. What it does not prove: that the planner will always recover. It might still get stuck. That's why the next beat exists.

## Loop Control Is Rate Limiting For An Unusual Caller

Without bounds, an agent that doesn't quite know how to finish a task will keep trying forever. It will emit `list_pods` over and over with slightly different filters. It will retry the same failed call ten times. It will refuse to admit it doesn't have the tool it needs.

A staff engineer recognizes the shape: this is a *misbehaving client*, and your dispatcher is a server. The reflexes that apply to any other misbehaving caller apply here, with new names.

The basic budgets:

| Budget | What it bounds | When it trips |
| --- | --- | --- |
| `max_iterations` | Round-trips with the model in this session | After N turns, even if the model is still requesting tools, return what we have |
| `max_total_tokens` | Aggregate input + output tokens this session | Cost ceiling. Catches runaway conversations early |
| `max_tool_calls` | Total tool invocations across the session | A model that calls 200 tools per session is broken |
| `per_tool_call_timeout` | Wall-clock for one handler | One slow tool can't anchor the whole agent |
| `per_session_wall_clock` | Total time spent on this user's request | User-visible patience budget |

In Go those are straightforward to express:

```go
type LoopBudget struct {
    MaxIterations int
    MaxToolCalls  int
    MaxTokens     int
    Deadline      time.Time
}

type LoopState struct {
    Iteration int
    ToolCalls int
    Tokens    int
    Started   time.Time
}

func (s *LoopState) Exceeded(b LoopBudget) (bool, string) {
    switch {
    case s.Iteration >= b.MaxIterations:
        return true, "iteration budget exhausted"
    case s.ToolCalls >= b.MaxToolCalls:
        return true, "tool-call budget exhausted"
    case s.Tokens >= b.MaxTokens:
        return true, "token budget exhausted"
    case time.Now().After(b.Deadline):
        return true, "wall-clock deadline exceeded"
    }
    return false, ""
}
```

Then there is the second class: behaviors that look bad even before any budget is exhausted. The agent should stop, not because it ran out of room, but because it's clearly *stuck*.

The signature behaviors and their controls:

| Signature | What it usually means | Control |
| --- | --- | --- |
| Same tool, same args, three turns in a row | Model is looping; result didn't change its plan | Detect and inject a "you've called this with these args already, the result was X" reminder, or stop and ask the user |
| Strictly increasing argument complexity | Model is brute-forcing through variations | Cap variants per tool per session |
| A tool that wasn't in the catalog | The model hallucinated a tool | Return a tool_result clearly listing the available tools |
| Empty content + no tool calls | Model gave up silently | Treat as terminal; surface to user |
| The model says "I'll just call tool X" but emits no tool_use block | Format degradation | Re-prompt or fail |

The repeat-call detection is worth a Go sketch because it's the one teams forget most:

```go
type CallFingerprint struct {
    Name string
    Hash [32]byte // sha256 of canonical args
}

func fingerprint(c ToolUse) CallFingerprint {
    canon := canonicalJSON(c.Input)
    return CallFingerprint{Name: c.Name, Hash: sha256.Sum256(canon)}
}

func (s *LoopState) RecordCall(c ToolUse) (repeat bool) {
    fp := fingerprint(c)
    s.recent[fp]++
    return s.recent[fp] > 2
}
```

When `RecordCall` returns true, the controller can either inject a synthetic tool_result ("you've already called this with these exact arguments; here was the prior result. Try something different.") or just stop the loop with an apology to the user. Either is better than letting the model spin.

The mental shift the staff engineer makes here:

> An agent's tool-calling pattern is a client traffic pattern. Treat it the way you'd treat any other unfamiliar caller hitting your API: rate-limit it, watch for abuse signatures, circuit-break when it misbehaves.

The agent is doing the same job as a buggy retry loop in a microservice. The same controls that keep one cluster from DDoSing another apply here, with a different vocabulary.

## Tool Calls Are Spans

Every tool invocation has a name, a set of arguments, a result, a latency, and a token cost. That is exactly the shape of a distributed-systems span.

If you're already running OpenTelemetry, treat the agent loop as a trace and each `(tool_use, tool_result)` pair as a span:

```go
func (d *Dispatcher) Run(ctx context.Context, call ToolUse) ToolResult {
    ctx, span := tracer.Start(ctx, "tool."+call.Name,
        trace.WithAttributes(
            attribute.String("tool.name", call.Name),
            attribute.String("tool.call_id", call.ID),
            attribute.Int("tool.args.bytes", len(call.Input)),
        ))
    defer span.End()

    t, ok := d.tools[call.Name]
    if !ok {
        span.SetStatus(codes.Error, "unknown tool")
        return ToolResult{ToolUseID: call.ID, IsError: true, Content: "unknown tool: " + call.Name}
    }
    result, err := t.Handler(ctx, call.Input)
    if err != nil {
        span.RecordError(err)
        span.SetAttributes(attribute.Bool("tool.is_error", true))
        return ToolResult{ToolUseID: call.ID, IsError: true, Content: err.Error()}
    }
    body, _ := json.Marshal(result)
    span.SetAttributes(attribute.Int("tool.result.bytes", len(body)))
    return ToolResult{ToolUseID: call.ID, Content: string(body)}
}
```

What lives on the span:

| Attribute | Why |
| --- | --- |
| `tool.name` | The first thing you slice by — which tools are slow, which are erroring |
| `tool.call_id` | Joins to the planner's tool_use_id for replay |
| `tool.args.bytes` / `tool.result.bytes` | Catches payload bloat (next beat) |
| `tool.is_error` | True / false counter for error rates |
| `llm.model`, `llm.input_tokens`, `llm.output_tokens` | On the parent agent span, not the tool span |
| `llm.iteration` | Which loop iteration this call belongs to |
| `agent.session_id` | The traceable thread through everything the user asked |

Critically: **do not put the raw arguments or the raw result on the span.** Hash, length, or summary, yes. Raw, no. Tool arguments often contain customer identifiers, sometimes credentials the model echoed back, and full results often contain user data. The span is going to your observability stack, which is going to your data warehouse. The credential-hygiene discipline from the API world applies here unchanged.

What this gives you in production:

- A dashboard of latency per tool name. If `list_events` is slow, you see it before users complain.
- An error-rate panel per tool. Model mis-using a tool shows up as a spike in `is_error`.
- A "calls per session" histogram. Sessions in the long tail are either ambitious or stuck.
- A replay flow. Given a session id, you can reconstruct the exact sequence of (model emitted X, dispatcher returned Y).

> Tool-call traces are the new distributed traces. Same shape, new caller.

The staff-level question is the one you already know:

> If a customer reports "the agent did the wrong thing twenty minutes ago," can the on-call reconstruct exactly what tools it called, with what arguments, in what order, with what results, without re-running the agent?

If the answer is no, observability is doing less work than the design assumes.

## Oversized Payloads Quietly Kill Agents

A handler returns a Pod object. The default reflex is to serialize the whole thing and hand it back. The default Pod object — with managed fields, owner references, conditions, full container statuses, sidecar metadata — is on the order of 8-20 KB of JSON. Add the last 1000 lines of logs and you're at 80 KB.

That looks fine in a Go process. It is a disaster in a tool result.

Two things happen:

- Every byte you return goes back to the model as input tokens. JSON tokenizes inefficiently — roughly one token per 3-4 characters. 80 KB of JSON is 20-30k tokens of input on the next turn. Multiply by ten tool calls and you've eaten the entire context window of most models.
- Even if it fits, you've made the model pay for it. Long inputs increase latency, increase cost, and *reduce quality* — models are measurably worse at finding the relevant fact in a 100k-token soup than in a 5k-token summary.

The fix is at the handler boundary: handlers return *summarized* shapes, not the full object.

A useful contrast:

| Return shape | Tokens | Model can answer "is this pod healthy?" |
| --- | --- | --- |
| Raw `*v1.Pod` JSON-encoded | ~5,000 | Yes, eventually |
| Trimmed Pod with status + container states | ~400 | Yes, immediately |
| `{phase, ready, restart_count, last_terminated}` | ~80 | Yes, immediately, cheaply |

Pick the third. The model is a budget-constrained reader. Feed it the *answer*, not the document.

Concretely:

```go
type PodSummary struct {
    Phase          string             `json:"phase"`
    Ready          bool               `json:"ready"`
    Node           string             `json:"node"`
    Containers     []ContainerSummary `json:"containers"`
    RestartCount   int                `json:"restart_count"`
    LastTerminated *Terminated        `json:"last_terminated,omitempty"`
    AgeSeconds     int64              `json:"age_seconds"`
}

type ContainerSummary struct {
    Name    string `json:"name"`
    Image   string `json:"image"`
    State   string `json:"state"`             // "running" | "waiting" | "terminated"
    Reason  string `json:"reason,omitempty"`  // e.g., "CrashLoopBackOff"
    Restart int    `json:"restart_count"`
}
```

For tools that genuinely need to return large data — logs, file contents, search results — the pattern is **return a windowed view plus a continuation token**:

```go
type LogsResult struct {
    Lines    []string `json:"lines"`
    Total    int      `json:"total_lines_in_window"`
    Truncated bool    `json:"truncated"`
    NextCursor string `json:"next_cursor,omitempty"`
}
```

The model gets the first 200 lines and a cursor. If it needs more, it calls again with `cursor=<next_cursor>`. The total payload per turn stays bounded, and the model decides how deep to go.

Hard rules worth defending:

| Rule | Why |
| --- | --- |
| Cap each tool result at a known byte limit (e.g., 16 KB) | Prevents one handler from consuming the context |
| Reject inputs above a known byte limit too | Model can't accidentally hand you 200 KB of pasted YAML |
| Summarize structured data; don't dump the raw object | Tokens are not free |
| Paginate list endpoints | The model can ask for more if it needs more |
| Truncate logs and indicate truncation explicitly | The model needs to know what it didn't see |

> Every byte you return to the model is paid for on the next turn, in latency, in cost, and in attention. Treat tool results like network payloads, not Go struct dumps.

A demo agent that returns full objects feels fine. A production agent that returns full objects spends an order of magnitude more per session than one that summarizes — and the summary version often answers better.

## Demo-Safe Anti-Patterns That Fail In Production

Several tool designs feel reasonable in a tutorial and corrode quickly in real systems. Worth naming them, because every team rediscovers them.

| Anti-pattern | What it looks like | What goes wrong |
| --- | --- | --- |
| **The `eval` tool** | A tool that takes a string of code and runs it | Model proposes arbitrary code. Dispatcher executes it. You've shipped RCE-as-a-feature. |
| **The omni-shell** | `run_command(cmd: string)` | Same as above, dressed differently. Cannot scope, audit, or rate-limit. |
| **The omni-HTTP** | `http_request(method, url, body)` | The model can hit any service the dispatcher can reach, including SSRF targets and internal admin APIs. |
| **The unbounded query** | `query_database(sql: string)` | `SELECT * FROM transactions` for a 10B-row table; the result blows the context window. Worse: write SQL. |
| **The credential-passthrough tool** | A tool that accepts a token and uses it to call something | If the planner's token has more authority than the user's session, you've laundered privilege. |
| **The introspective omnitool** | `call_any_tool(name, args)` indirection layer | Hides the actual call site, breaks per-tool authorization, breaks observability. |
| **The full-object return** | Handler returns the raw service response | Context bloat, sensitive fields leaked, model overwhelmed. Beat 11. |
| **The infinite retry tool** | Internally retries forever on transient errors | The agent stalls on a turn for minutes. The model never sees the failure. |
| **The result-by-side-effect tool** | Returns "ok"; the model has to call another tool to see what happened | Doubles round-trips. Loses determinism. |
| **The hidden-cost tool** | Cheap to call from the model's perspective; calls a paid API per invocation | Token budget bounds nothing. The model bursts and bills explode. |
| **The string-error tool** | Returns `"error: see logs"` | The model has no way to recover; the user has no way to know what happened. |

Each one passes a demo. Each one fails the same staff review: *can I describe in one sentence what this tool does, when the model should call it, and what the worst-case blast radius is if it's called wrong?* If the description is "anything," the design is the antipattern.

The corrective move is the same in every case: *narrow the tool*. Replace `run_command` with `restart_pod`. Replace `query_database` with `count_users_in_tenant(tenant_id)`. Replace `http_request` with `lookup_customer(customer_id)`. Each narrowing gives you back the ability to authorize, audit, rate-limit, and reason.

> Demo agents look powerful because their tools are wide. Production agents are powerful because their tools are *narrow* and there are *many of them*.

That sentence is the difference between a Twitter demo and a system on-call.

## MCP Is The Tool Surface As A Network Protocol

Everything above lives inside *one* Go binary, with the tools and the agent loop in the same process. That works when one team owns both.

It stops working when:

- The tools live in a different process you don't own (a database, a code-search service, a wiki).
- You want the same tools available to multiple agents and clients (Claude Desktop, Cursor, your own CLI, an internal triage bot).
- You want the tool surface to evolve independently of the agent.

That's the problem **MCP** — the Model Context Protocol, originally specified by Anthropic and now adopted across several clients — was built for. In one line: MCP is the tool surface as a JSON-RPC-like protocol over stdio or HTTP.

The shape:

```text
MCP server  exposes:  list_tools, call_tool, list_resources, read_resource
MCP client  consumes: connects to a server, advertises the server's tools
                      to the LLM, routes tool_use to call_tool over MCP
```

Concretely, a Kubernetes triage MCP server exposes `get_pod`, `get_pod_logs`, `list_events` over an MCP connection. Any MCP-aware client — Claude Code, Cursor, Claude Desktop, a custom Go app — connects and, *without writing any glue*, gets those tools available to its agent. The contract is the protocol, not the binary.

What MCP gives you:

| Capability | Why it matters |
| --- | --- |
| **Portable tools** | Write the tool once; expose it to any client that speaks MCP |
| **Process isolation** | The k8s tools run in a binary that has the k8s credentials; the agent doesn't |
| **Tool surfaces as products** | Teams can ship MCP servers the way they ship gRPC services |
| **Resources separate from tools** | MCP also models "things the model can read" — files, schemas, docs — distinctly from tools |
| **Standard discovery** | `list_tools` is part of the protocol, so a client can introspect a server it just connected to |

What MCP does not give you:

| What MCP doesn't do | Still your problem |
| --- | --- |
| Decide which tools to ship | Tool surface design is the same problem from beat 5 |
| Authentication / authorization | MCP servers need their own auth story (mTLS, OAuth, etc.) |
| Confirmation flows for writes | Same dispatcher policies, just behind a network |
| Observability | You still wrap each call in a span |
| Sandboxing untrusted code | Out of scope |

> MCP standardizes the *wire format* of "here are some tools." It does not standardize away the design problem of what those tools should be.

When to bother:

- If you are shipping a tool surface for *other people's agents* to consume — yes. That is exactly what MCP is for.
- If you are running one agent in one binary, hitting tools you own, in the same repo — no. The in-process pattern from beats 5-8 is simpler.
- If you want to plug a third-party tool surface (Sentry's MCP server, a database's MCP server) into your own agent — yes. That's the consumer case.

The pattern that holds up: keep your dispatcher abstract over *where* a tool lives. Some are local Go functions. Some are MCP calls to a server you run. Some are MCP calls to a server somebody else runs. The agent loop doesn't care; the dispatcher routes.

## What Falls Apart If You Pull One Piece Out

The pieces reinforce each other. Look at what happens if you remove any single one:

| Piece removed | What still works | What breaks |
| --- | --- | --- |
| The four-component frame | Code still runs | Discussions about who is responsible for what fail; bugs get assigned wrong |
| Tool descriptions | Tools still callable | Model picks the wrong tool, picks no tool, or hallucinates arguments |
| Narrow tool shapes | Model can do "anything" | No way to authorize, audit, rate-limit, or test |
| Confirmation gates on writes | Reads still safe | First production restart from a hallucinated call is your last good night of sleep |
| Idempotency keys on non-idempotent writes | Calls go through | Retries and reruns double-charge, double-mail, double-page |
| Parallel tool calls | Behavior correct | Agent is 3-10x slower than it should be |
| Useful error messages | Model errors gracefully | Model gets stuck on rich-looking but uninformative failures |
| Loop control | Sessions complete on happy path | Stuck sessions eat your token budget and your patience |
| Observability | Demo works | Cannot debug production incidents; cannot improve the agent over time |
| Payload caps | Short sessions fit | Long sessions blow the context window mid-conversation |
| Anti-pattern discipline | Demos look great | First real customer's first creative prompt finds the eval tool |

Every one of those is recoverable if you discover it early. Several are not, if you discover it after launch.

The recurring shape, from beat 1, holds:

```text
planner proposes
  ->  dispatcher executes under policy
       ->  loop controller bounds
            ->  tool surface defines what is possible
```

Each arrow is a place where something can go wrong, and each thing it does is a separate decision. *The model decided to call the tool. It did not decide whether the call was safe, whether the tool exists, whether the arguments are valid, whether the result will fit, or whether the loop should continue. Your code decided all of that.* Confusing the two is how tool-using systems fail in interesting ways; keeping them clean is how they survive contact with real users.

## The Staff Bar

The staff bar is not:

```text
We hooked up function calling.
```

The staff bar is:

```text
We know exactly what each tool proves, how the dispatcher gates writes, how
errors get back to the planner usefully, how the loop terminates, how the
trace explains every decision after the fact, how the payload sizes stay
sane, and how the on-call engineer can replay any session our customers
complain about — and that engineer can answer all of those questions out
loud, today, without opening a wiki.
```

Defend those lines and most of the catastrophic agent failures you will ever read about become impossible in your system. The model has hands, the hands have a wrist, the wrist has a controller, the controller logs what it did.

A model with tools can now *do* things in your world. The next obvious move is the opposite direction: let the model *look things up* from your world at request time, without requiring you to pre-baked every fact into a tool. That is the retrieval problem — and the next topic.
