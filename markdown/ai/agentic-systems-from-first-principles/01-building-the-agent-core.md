# Building the agent core

Suppose you want a program that can answer this question:

> Why does `payments-api` keep restarting in the `checkout` namespace?

We will build a small Kubernetes investigator in Go. It can read a pod, its events, and its logs. It can ask a model which piece of evidence to inspect next. It cannot change the cluster.

Three read operations are enough to make every handoff visible. We can add MCP, a framework, and more tools after the basic system makes sense.

![Chapter map: question, proposal, checked work, recorded outcome](assets/chapter-map-01.svg)

> [!NOTE]
> Keep the roles apart: the model proposes; Go checks, performs, and records. The full `RunState` and `Reducer` here are sketches. Chapter 3 implements the tool-call slice.

## Who is involved?

Picture one investigation, called a *run*. A run begins with the person's question and ends with an answer or a recorded failure.

| Part | What it does |
| --- | --- |
| Caller | Starts a run with a question. The caller could be a CLI today and Slack later. |
| Runner | Coordinates one turn at a time and decides when the run is finished. This is Go code. |
| Model adapter | Sends selected information to an LLM and turns its response into a Go value. |
| Tool registry | Lists the operations the model may request and links each name to Go code. It does not run them. |
| Dispatcher | Validates a proposed call, checks policy, and runs the selected tool. |
| Policy | Checks whether a proposed operation is permitted for this run. |
| Kubernetes tools | Perform narrow actions such as reading a pod or fetching logs. |
| Run store | Records what happened so a run can be inspected or resumed. |

![Components of the Kubernetes investigator](assets/system-components.svg)

Here is the order for one turn. The runner reads the current run, sends a compact view of it and the available tools to the model, receives a proposal, checks it, executes one allowed tool, and records the result. If the model returns an answer, the runner finishes the run. Otherwise the next turn begins with the new evidence.

> [!NOTE]
> The model does not receive a Kubernetes client or a Go function. It sees descriptions of the available operations. The runner owns their execution.

We will implement the registry, dispatcher, policy, and run store as the guide progresses. The code fragments below share types as the chapter develops; the complete runnable program comes after we implement those parts.

## The decision we want help with

First, consider a program with no model. An `Observation` is something the program learned from Kubernetes. An `Action` is the next operation it chooses.

```go
type Observation struct {
	Source       string
	Text         string
	Phase        string
	RestartCount int32
	Reason       string
}

type Action string

const (
	GetPodLogs Action = "get_pod_logs"
	ListEvents Action = "list_events"
	Stop       Action = "stop"
)

func nextAction(o Observation) Action {
	switch {
	case o.RestartCount > 0:
		return GetPodLogs
	case o.Phase == "Pending":
		return ListEvents
	default:
		return Stop
	}
}
```

The paths are fixed. Given the same observation, this function picks the same action. We can read the branches, test them, and know why it asked for logs.

Now imagine that the pod is `Running`. Its logs mention a failed readiness probe, a missing secret, and a timeout from another service. Which clue deserves attention? Should we fetch events, inspect the Deployment, or stop because the answer is already clear?

We could write more branches. For a narrow, well understood problem, that may still be the best choice. Here we want the program to handle questions whose next step depends on messy evidence. We will let the model propose that next step.

## What the model actually returns

The model has two possible responses: propose one tool call, or provide a final answer. For example, it might propose:

```json
{
  "tool_call": {
    "name": "get_pod_logs",
    "arguments": {
      "namespace": "checkout",
      "pod": "payments-api-7d9c8b6f8b-k4m2p"
    }
  }
}
```

This is a request, not a Kubernetes operation. The runner still needs to check whether `get_pod_logs` exists, whether its arguments are valid, and whether this run may use it.

We need a few Go types to carry that request. An `Investigation` holds the question and the evidence gathered so far:

```go
type Investigation struct {
	Goal     string
	Evidence []Observation
	Step     int
}
```

A `ToolDefinition` is the description sent to the model. `InputSchema` uses JSON Schema, a machine-readable list of allowed fields, their types, and which fields are required. We use `json.RawMessage` because each tool has a different schema; Go can retain those JSON bytes until the registry handles them.

```go
type ToolDefinition struct {
	Name        string
	Description string
	InputSchema json.RawMessage
}
```

The model adapter converts a provider's response into these application types:

```go
type ToolCall struct {
	Name      string          `json:"name"`
	Arguments json.RawMessage `json:"arguments"`
}

type Decision struct {
	ToolCall    *ToolCall `json:"tool_call,omitempty"`
	FinalAnswer string    `json:"final_answer,omitempty"`
}

type Decider interface {
	Decide(
		ctx context.Context,
		investigation Investigation,
		tools []ToolDefinition,
	) (Decision, error)
}
```

`Decision` is an application type. A model provider may encode tool calls differently on the wire; the adapter translates them. The runner must also reject a decision that contains both a tool call and an answer, or neither one. We will write that validation when we implement the runner.

The *tool registry* connects the model-facing `ToolDefinition` to a Go tool. It answers two questions: "Which tools should I advertise?" and "Which implementation belongs to this name?" Chapter 2 gives argument checks, authorization, and execution to a separate dispatcher. That boundary matters: a catalog of tools can be shared, while a run's permission to use them may differ.

> [!IMPORTANT]
> Treat the model response as untrusted input. Valid JSON proves that it can be parsed. It does not prove that the requested operation exists or is allowed.

![One decision through the agent loop](assets/agent-decision-loop.svg)

For this guide, *agent* means a program that lets a model choose the next step while Go controls the work that follows. That is a deliberately narrow definition. It lets us point to the exact line where a model decision enters the program.

> [!CAUTION]
> Avoid a first tool shaped like `run_shell(command string)`. Its arguments are hard to constrain, and it gives the model the process's shell permissions. A tool such as `get_pod_logs(namespace, pod)` has a much smaller surface.

One question remains before we can build the loop: what does the runner remember between decisions?

## What belongs in a run

The simplest answer is "the chat transcript." Save every user message, model response, and tool result, then send the whole slice back to the model.

That works for a demo. It is not enough to resume a run. The transcript may say that the model requested logs, but it may not say whether the call was approved, completed, or interrupted. A thousand lines of logs may also be useful evidence without belonging in every later model request.

We need two related views:

- **Run state** tells the program where the investigation stands.
- **Model context** is the smaller view the runner builds for the next model call.

> [!NOTE]
> Model context is derived from run state. Keeping them separate lets us retain an audit trail without filling the model's context window with every previous byte.

A first `RunState` might look like this:

```go
type RunStatus string

const (
	RunRunning   RunStatus = "running"
	RunCompleted RunStatus = "completed"
	RunFailed    RunStatus = "failed"
)

type RunState struct {
	RunID         string
	Status        RunStatus
	Investigation Investigation
	PendingCall   *ToolCall
	FinalAnswer   string
}
```

The `Investigation` is the business part: question, evidence, and step count. The other fields tell the runner whether to continue, wait, or return an answer. We store them together because they describe one run.

The snapshot tells us where we are. To learn how we got there, we can record events.

## Why call it a reducer?

Before code, the vocabulary:

| Term | Meaning here | Example |
| --- | --- | --- |
| Event | A fact that has happened. | `ToolCallCompleted` |
| Effect | Work the program should perform outside its state calculation. | `ExecuteToolCall` |
| Transition function | Takes current state and one event; returns new state and requested effects. | `Reduce(state, event)` |

*Reducer* is a common name for that transition function. In functional programming, a reduce or fold operation applies a function repeatedly to turn a sequence into one value. Here, a sequence of events becomes the current run state:

```text
initial state + event 1 + event 2 + ... -> current state
```

The name has no special AI meaning. You can call the function `Transition` if that reads better in your code. We use `Reducer` because [12-Factor Agents](https://github.com/humanlayer/12-factor-agents) calls this pattern a "stateless reducer": the function receives all the state it needs and keeps no hidden memory between calls.

For our investigation, events have past-tense names because they record facts:

```go
type Event interface {
	eventName() string
}

type RunStarted struct {
	RunID string
	Goal  string
}

func (RunStarted) eventName() string { return "run_started" }

type ModelDecisionRecorded struct {
	Decision Decision
}

func (ModelDecisionRecorded) eventName() string {
	return "model_decision_recorded"
}

type ToolCallCompleted struct {
	CallID      string
	Observation Observation
}

func (ToolCallCompleted) eventName() string {
	return "tool_call_completed"
}
```

`ToolCallCompleted` reports what happened. `ExecuteToolCall` asks for work, so it is an effect:

```go
type Effect interface {
	effectName() string
}

type AskModel struct{}

func (AskModel) effectName() string { return "ask_model" }

type ExecuteToolCall struct {
	Call ToolCall
}

func (ExecuteToolCall) effectName() string {
	return "execute_tool_call"
}
```

The transition function can now be written as a Go type:

```go
type Reducer func(
	state RunState,
	event Event,
) (RunState, []Effect, error)
```

One short run would pass through it like this:

| Event received | State after the event | Effect requested |
| --- | --- | --- |
| `RunStarted` | A running investigation holds the caller's goal. | `AskModel` |
| `ModelDecisionRecorded` with `get_pod_logs` | The proposed call is pending. | `ExecuteToolCall` |
| `ToolCallCompleted` | The observation is added; the pending call is cleared. | `AskModel` |
| `ModelDecisionRecorded` with an answer | The answer is stored; the run is complete. | None |

This is the successful path. We will add events for rejected proposals, tool errors, and timeouts when we implement the effect runner.

![Events, state, and effects around the reducer](assets/event-reducer-loop.svg)

The **effect runner** performs requested work. It calls the model adapter for `AskModel`. For `ExecuteToolCall`, it uses the dispatcher, which looks up the tool and checks policy before calling it. Its result becomes another event. The reducer itself does no network I/O.

> [!IMPORTANT]
> Given the same state and event, the reducer should return the same next state and effects. That makes its decisions testable without a model or a cluster.

If we persist events, rebuilding state is a fold over them:

```go
func Rebuild(events []Event, reduce Reducer) (RunState, error) {
	var state RunState

	for _, event := range events {
		next, _, err := reduce(state, event)
		if err != nil {
			return RunState{}, err
		}
		state = next
	}

	return state, nil
}
```

`Rebuild` discards the returned effects. It reconstructs what the program knew; it must not call the model or Kubernetes again. A failed test can print and replay its event sequence without spending tokens. A restarted process can see that a tool call was pending and decide how to recover.

> [!CAUTION]
> Replay does not guarantee exactly-once tool execution. The process may crash after Kubernetes accepts a call but before it records `ToolCallCompleted`. Stable call IDs, idempotent tools, and recovery rules belong in the effect runner section.

The model proposal, run state, and transition are defined. The registry and effect runner still need Go implementations. We will start with `get_pod_logs`.
