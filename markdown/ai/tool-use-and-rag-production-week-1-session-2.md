# Tool Use And RAG In Production

Week 1, Session 2. A practical tutorial on reliable tool use, robust retrieval, and production RAG systems that refuse to answer when evidence is weak.

Written at a staff-engineer bar: not "how do I make a demo answer questions", but "how do I make an AI system dependable when the corpus is large, users are vague, tools fail, permissions matter, and unsupported answers create real risk."

The implementation snippets use Go because the topic rewards explicit types, `context.Context`, timeouts, goroutines, and clear ownership boundaries.

By the end, the reader should be able to build a small Go service that exposes a typed tool to a model, retrieves evidence from a document corpus, gates unsupported answers, and knows what has to change before that prototype becomes production-grade.

Runnable companion lab:

```text
cd markdown/ai/assets/tool-use-and-rag-production-week-1-session-2/go-rag-lab
go run .
```

That lab uses only the Go standard library. It simulates the model's tool call, dispatches `search_docs`, runs lexical plus semantic-style retrieval over a tiny in-memory corpus, reranks evidence, applies an evidence gate, and prints an answer with citations. The point is not that the fake retriever is production search. The point is that the shape is real: tool call -> runtime policy -> retrieval -> rerank -> evidence gate -> cited answer.

## Journey Map

This session has three arcs.

First, we make tool use concrete. The model does not execute tools. It proposes structured calls, and your runtime validates, authorizes, executes, observes, and feeds results back.

Second, we build retrieval from the bottom up. Vector search gives semantic recall, BM25 gives literal recall, metadata filters enforce the allowed search space, rerankers improve precision, and query rewriting helps users say messy things without losing intent.

Third, we design the system that sits around those pieces. Semantic caching, partial failure handling, evals, tracing, citation contracts, and refusal behavior are what turn RAG from a demo into production software.

Hard truth: "no hallucinations" is not a model feature. It is a product contract implemented through evidence gating, answer constraints, citations, abstention, evals, and operational discipline. If the design allows the model to answer without evidence, the system has chosen hallucination as an acceptable failure mode.

## Beat 0: Build One Small Thing First

The learner target is a tiny support assistant:

```text
User question:
  "How do I recover checkout latency after a deploy?"

Model proposes:
  search_docs({query, top_k, product})

Your Go runtime:
  validates the JSON
  compiles tenant and visibility policy from the authenticated user
  searches accessible chunks
  reranks candidates
  refuses if evidence is weak
  returns cited evidence

Answer layer:
  answers only from retrieved evidence
```

Everything in the rest of the tutorial is just a production-strength version of that loop. If a concept does not help the reader build or harden that loop, it is trivia for this session.

## Beat 0.5: The Whole System On One Request

Before learning the pieces, see the complete request path.

![End-to-end tool RAG request flow](assets/tool-use-and-rag-production-week-1-session-2/e2e-tool-rag-flow.svg)

Read the diagram left to right, then bottom to top:

| Step | System | What crosses the boundary | Code idea |
| --- | --- | --- | --- |
| 1 | User to model | Natural language question | `"How do I recover checkout latency after a deploy?"` |
| 2 | Model to runtime | Tool call proposal | `ToolCall{Name: "search_docs", ArgumentsJSON: ...}` |
| 3 | Runtime dispatcher | Validated typed args | `SearchDocsArgs` |
| 4 | Runtime policy | User scope plus optional hints | `UserScope` and product filter |
| 5 | Retrieval layer | Candidate chunks | BM25 hits plus vector hits |
| 6 | Fusion layer | Merged candidate IDs | reciprocal rank fusion |
| 7 | Reranker | Scored evidence candidates | query plus chunk judged together |
| 8 | Evidence gate | Pass or refuse decision | `EvidenceGate` |
| 9 | Answer model | Evidence bundle with source IDs | prompt assembly |
| 10 | User | Cited answer or refusal | answer includes `[S1]`, `[S2]` |

That is the spine. Every snippet in this note should attach to one row in that table. If a snippet does not fit, it is either a helper or a production hardening layer.

The companion lab follows the same spine:

| Lab piece | Why it exists |
| --- | --- |
| `ToolCall`, `SearchDocsArgs`, `ToolResult` | Show the wire contract between model and Go runtime |
| `Dispatch` or `DispatchTool` | Turn a proposed call into real code execution |
| `CompilePolicy` | Build mandatory filters from authenticated runtime state |
| `LexicalRetriever`, `SemanticRetriever` | Show why hybrid search exists |
| `ReciprocalRankFusion` | Merge results from different retrievers |
| `Reranker.Score` | Reorder candidates by answer usefulness |
| `EvidenceGate` | Decide whether the system is allowed to answer |
| `BuildAnswer` | Produce a cited answer from evidence |

## Beat 1: A Tool Call Is A Proposal, Not An Execution

Start with the most important boundary.

When a model "calls a tool", it emits a structured request. It might look like `search_docs({"query": "redis failover quorum"})`. That request is not execution. It is a proposal sent to your application. Your application owns the actual call.

That boundary is where production safety lives.

```text
user asks
   |
   v
model plans
   |
   | emits tool call proposal
   v
your runtime validates schema, auth, budget, idempotency
   |
   | executes real code only if allowed
   v
tool result goes back to model
   |
   v
model answers from result
```

The model is the planner. Your runtime is the dispatcher. The tool schema is the contract. The loop controller decides when to stop.

If you blur those roles, you get systems that look clever in a demo and become unsafe in production. The model should not be trusted to enforce permissions, retry budgets, destructive-action gates, or data isolation. It can request. Your system decides.

## Beat 2: Tool Schema Design Is API Design For A Probabilistic Caller

A tool schema has two audiences.

The JSON Schema is for your validator. It enforces shape: required fields, enums, object structure, and whether extra properties are allowed.

The name and descriptions are for the model. They influence when the model selects the tool and how it fills the arguments.

That means a good tool schema is not just "valid JSON." It is a behavioral contract.

```go
var SearchDocsTool = map[string]any{
	"type": "function",
	"name": "search_docs",
	"description": strings.Join([]string{
		"Search indexed product documentation for factual support.",
		"Use when the user asks a question that requires current or private documentation.",
		"Do not use for arithmetic, summarizing text already provided in the chat,",
		"or questions outside the user's tenant and product scope.",
		"Returns ranked chunks with source_id, title, url, metadata, and text.",
	}, " "),
	"parameters": map[string]any{
		"type": "object",
		"properties": map[string]any{
			"query": map[string]any{
				"type":        "string",
				"description": "The user's information need, rewritten as a concise search query.",
			},
			"top_k": map[string]any{
				"type":        "integer",
				"minimum":     1,
				"maximum":     20,
				"description": "Number of candidate chunks to retrieve before reranking.",
			},
			"product": map[string]any{
				"type":        []string{"string", "null"},
				"description": "Optional product scope when explicit in the user's request. Use null when not specified.",
			},
			"doc_type": map[string]any{
				"type":        []string{"string", "null"},
				"description": "Optional document type such as runbook, incident, or guide. Use null when not specified.",
			},
		},
		"required":             []string{"query", "top_k", "product", "doc_type"},
		"additionalProperties": false,
	},
	"strict": true,
}
```

Notice the hidden design choices.

`query` is a search query, not raw user text. The model is allowed to rewrite the question into something more retrievable.

`product` and `doc_type` are optional narrowing hints. Tenant, visibility, region, and classification filters should not come from the model. They come from the authenticated runtime scope.

`additionalProperties: false` is not pedantry. It keeps the model from inventing fields like `"include_private": true`.

`strict: true` is a production default when your API supports it. If strict schema adherence is unavailable, you still validate on your side and reject malformed calls.

One practical strict-schema wrinkle: optional fields should usually be modeled as required nullable fields. That is why `product` and `doc_type` are required but accept `null`. The caller gets a stable shape, while the model still has a way to say "not specified."

### Read The Schema Like A Form

The `SearchDocsTool` value is just a Go map that will be serialized to JSON and sent to the model. It is easier to understand if you imagine a form:

```text
Tool name:
  search_docs

Tool purpose:
  Search indexed product documentation for factual support.

Allowed input form:
  query: string
  top_k: integer between 1 and 20
  product: string or null
  doc_type: string or null
```

Now map that back to the schema:

| Schema field | Plain meaning |
| --- | --- |
| `type: "function"` | This tool is a callable function-style tool, not a built-in web search or file search tool. |
| `name: "search_docs"` | The model must use this exact name if it wants this tool. Your dispatcher routes by this string. |
| `description` | Runtime instructions for the model: when to call it, when not to call it, and what it returns. |
| `parameters` | The JSON Schema for the argument object the model must produce. Think "function input type." |
| `type: "object"` inside `parameters` | The tool takes one JSON object as input, like `{"query":"...", "top_k":5}`. |
| `properties` | The fields allowed inside that input object. In Go terms, this is like the fields of a struct. |
| `required` | Fields that must appear. With strict schemas, optional values are often represented as required fields that can be `null`. |
| `additionalProperties: false` | The model cannot invent extra keys outside `properties`. |
| `strict: true` | Ask the API to enforce the schema tightly when generating function-call arguments. |

So this schema:

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "top_k": {"type": "integer"}
  },
  "required": ["query", "top_k"],
  "additionalProperties": false
}
```

means:

```go
type SearchDocsArgs struct {
	Query string `json:"query"`
	TopK  int    `json:"top_k"`
}
```

The schema is what the model sees. The Go struct is what your runtime decodes into after the model proposes a call. They must describe the same shape, or your dispatcher will reject the call.

## Beat 3: Narrow Tools Beat Omnitools

The seductive bad tool is always the same shape.

```json
{
  "name": "run_query",
  "description": "Run any query against the docs system.",
  "parameters": {
    "type": "object",
    "properties": {
      "query": {"type": "string"}
    },
    "required": ["query"]
  }
}
```

It feels flexible. It is actually an authorization and observability hole.

Compare it with a narrow surface.

```go
var ToolSurface = []string{
	"search_docs(query, top_k, product, doc_type)",
	"get_source(source_id)",
	"get_recent_incidents(service, since)",
	"create_support_ticket(summary, evidence_ids)",
	"request_human_approval(action, reason)",
}
```

Each tool has one job, one authorization policy, one rate limit, one audit story, and one output shape.

The staff-level question is not "can the model figure it out?" The staff-level question is "what mistake is still possible after the schema, runtime policy, and tool descriptions have all done their jobs?"

## Beat 4: The Dispatcher Is Where Trust Becomes Code

Do not start with a framework. Start with one tool and one `switch`.

```go
type SearchDocsArgs struct {
	Query   string  `json:"query"`
	TopK    int     `json:"top_k"`
	Product *string `json:"product"`
	DocType *string `json:"doc_type"`
}

func (a *SearchDocsArgs) Validate() error {
	if len(a.Query) < 2 || len(a.Query) > 500 {
		return fmt.Errorf("query must be between 2 and 500 characters")
	}
	if a.TopK < 1 || a.TopK > 20 {
		return fmt.Errorf("top_k must be between 1 and 20")
	}
	return nil
}

type ToolCall struct {
	ID            string `json:"id"`
	Name          string `json:"name"`
	ArgumentsJSON string `json:"arguments_json"`
}

type ToolResult struct {
	ToolCallID string         `json:"tool_call_id"`
	OK         bool           `json:"ok"`
	Payload    map[string]any `json:"payload"`
}

type UserScope struct {
	TenantID string
	Products []string
}

func DispatchTool(ctx context.Context, call ToolCall, scope UserScope) ToolResult {
	switch call.Name {
	case "search_docs":
		return dispatchSearchDocs(ctx, call, scope)
	default:
		return fail(call.ID, "unknown_tool", call.Name)
	}
}

func dispatchSearchDocs(ctx context.Context, call ToolCall, scope UserScope) ToolResult {
	var args SearchDocsArgs
	if err := decodeStrict(call.ArgumentsJSON, &args); err != nil {
		return fail(call.ID, "invalid_arguments", err.Error())
	}
	if err := args.Validate(); err != nil {
		return fail(call.ID, "invalid_arguments", err.Error())
	}
	if !canReadProduct(scope, args.Product) {
		return fail(call.ID, "not_authorized", "requested product is outside caller scope")
	}

	toolCtx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()

	payload, err := SearchDocs(toolCtx, args, scope)
	if err != nil {
		if toolCtx.Err() == context.DeadlineExceeded {
			return fail(call.ID, "timeout", "search_docs exceeded its time budget")
		}
		return fail(call.ID, "tool_failed", err.Error())
	}

	return ToolResult{
		ToolCallID: call.ID,
		OK:         true,
		Payload:    payload,
	}
}

func decodeStrict(argumentsJSON string, dst any) error {
	dec := json.NewDecoder(strings.NewReader(argumentsJSON))
	dec.DisallowUnknownFields()
	return dec.Decode(dst)
}

func canReadProduct(scope UserScope, requested *string) bool {
	if requested == nil {
		return true
	}
	for _, product := range scope.Products {
		if product == *requested {
			return true
		}
	}
	return false
}

func fail(callID, code, detail string) ToolResult {
	return ToolResult{
		ToolCallID: callID,
		OK:         false,
		Payload: map[string]any{
			"error":  code,
			"detail": detail,
		},
	}
}

func SearchDocs(ctx context.Context, args SearchDocsArgs, scope UserScope) (map[string]any, error) {
	// The retrieval beats below replace this stub with real hybrid search.
	return map[string]any{
		"status": "OK",
		"hits":   []any{},
	}, nil
}
```

Now the moving parts are visible:

```text
ToolCall        what the model proposed
SearchDocsArgs  the JSON arguments for this one tool
UserScope       what the logged-in user is allowed to access
ToolResult      what your runtime sends back to the model
```

Only after this gets repetitive should you introduce a registry. A registry is just this same `switch` turned into a map of names to handlers.

The important sequence is:

validate JSON, validate schema, authorize against caller scope, enforce read or write policy, run with timeout, return typed success or typed failure.

Do not pass raw tool errors back as unstructured prose. Models handle typed errors better because they can choose the next action: retry, ask the user, search differently, or abstain.

## Beat 5: Parallel Tool Calls Are A Latency Optimization With A Consistency Cost

Parallel calls are attractive because many tool calls are independent reads.

Example: "Compare the current runbook with last week's incidents for checkout latency." The model might call `search_docs`, `get_recent_incidents`, and `get_service_slo` in the same turn.

That can be good. It avoids three model round trips.

It can also be dangerous. Parallel tool calls can observe different points in time, hit different rate limits, fail independently, and create partial evidence.

Production code should assume multiple calls even when most examples show one.

```go
func DispatchMany(ctx context.Context, calls []ToolCall, scope UserScope) []ToolResult {
	var wg sync.WaitGroup
	results := make([]ToolResult, len(calls))

	for i, call := range calls {
		wg.Add(1)
		go func(i int, call ToolCall) {
			defer wg.Done()
			defer func() {
				if recovered := recover(); recovered != nil {
					results[i] = ToolResult{
						ToolCallID: call.ID,
						OK:         false,
						Payload: map[string]any{
							"error":  "dispatcher_failed",
							"detail": fmt.Sprint(recovered),
						},
					}
				}
			}()
			results[i] = DispatchTool(ctx, call, scope)
		}(i, call)
	}

	wg.Wait()
	return results
}
```

The hard part is not starting goroutines. The hard part is defining what the model is allowed to do with partial evidence.

Use a result contract like this.

```json
{
  "tool_call_id": "call_42",
  "ok": false,
  "payload": {
    "error": "timeout",
    "retryable": true,
    "user_visible": false,
    "safe_next_steps": ["retry_once", "answer_with_missing_evidence_warning", "ask_user_to_narrow_scope"]
  }
}
```

For production RAG, partial failure rules should be explicit.

| Situation | System behavior |
| --- | --- |
| One of several evidence tools fails, but remaining evidence fully answers | Answer with citations, mention unavailable evidence only if material |
| Retrieval fails completely | Do not answer from memory |
| Permission-filtered search returns nothing | Say no accessible evidence was found, not "the answer is no" |
| Reranker times out | Fall back to fused retrieval only if evals show acceptable precision |
| Write tool fails after a read tool succeeds | Never imply the write happened |

The unspoken truth: partial evidence is where hallucinations sneak in wearing an "operational degradation" badge. If your fallback path lets the model answer without evidence, your fallback is the hallucination path.

## Beat 6: RAG Is Two Pipelines, Not One Feature

A RAG system has an offline indexing pipeline and an online answering pipeline.

![RAG offline and online pipelines](assets/tool-use-and-rag-production-week-1-session-2/rag-two-pipelines.svg)

The offline pipeline optimizes for completeness, reproducibility, and freshness lag. The online pipeline optimizes for latency, relevance, permission safety, and answer quality.

Most RAG failures become easier once you ask which pipeline owns the failure.

If the right document was never indexed, the online retriever cannot save you.

If the right chunk exists but does not retrieve, the retrieval strategy owns it.

If the right chunk retrieves but the model ignores it, prompt assembly or answer constraints own it.

If the model answers without retrieved evidence, the product contract owns it.

## Beat 7: Chunking Chooses The Unit Of Truth

Chunks are not an implementation detail. They are the unit of retrieval, citation, and evidence.

Bad chunking creates impossible downstream work. A reranker cannot confidently select a chunk that contains half a procedure. A model cannot cite a source that says "step 4: restart it" without steps 1 to 3.

A practical default for docs is structure-aware chunking: split by headings, preserve heading paths, then split oversized sections by token budget with overlap.

```go
type Chunk struct {
	ChunkID     string            `json:"chunk_id"`
	SourceID    string            `json:"source_id"`
	Title       string            `json:"title"`
	HeadingPath string            `json:"heading_path"`
	Text        string            `json:"text"`
	Metadata    map[string]string `json:"metadata"`
}

type MarkdownSection struct {
	HeadingPath string
	Body        string
}

func ChunkMarkdown(sourceID, title, markdown string, metadata map[string]string) []Chunk {
	sections := SplitMarkdownSections(markdown)
	chunks := make([]Chunk, 0, len(sections))

	for sectionNumber, section := range sections {
		parts := SplitWithOverlap(section.Body, 3200, 500)
		for partNumber, text := range parts {
			chunks = append(chunks, Chunk{
				ChunkID:     fmt.Sprintf("%s:%d:%d", sourceID, sectionNumber, partNumber),
				SourceID:    sourceID,
				Title:       title,
				HeadingPath: section.HeadingPath,
				Text:        fmt.Sprintf("%s\n%s\n\n%s", title, section.HeadingPath, text),
				Metadata:    metadata,
			})
		}
	}

	return chunks
}
```

The prefix `title + heading_path` is deliberate. It gives each chunk local context even when retrieved alone.

A good chunk should usually answer one narrow question. A source document can answer many questions. Confusing those two is a common cause of bloated prompts and weak citations.

## Beat 8: Hybrid Search Covers Two Different Kinds Of Memory

Vector search is good at semantic similarity. BM25 is good at exact words, identifiers, errors, names, ticket IDs, API fields, and version strings.

Production retrieval usually needs both.

The retrieval pattern:

```text
query
  -> vector search top 100
  -> BM25 search top 100
  -> merge with reciprocal rank fusion
  -> apply metadata filters
  -> rerank top 50
  -> keep top 8 to 12 evidence chunks
```

Reciprocal rank fusion is a strong default because it combines ranks, not raw scores. Vector similarity and BM25 scores are not naturally comparable.

```go
type SearchHit struct {
	ChunkID  string            `json:"chunk_id"`
	Score    float64           `json:"score"`
	Text     string            `json:"text"`
	Metadata map[string]string `json:"metadata"`
}

type FusedHit struct {
	ChunkID string
	Score   float64
}

func ReciprocalRankFusion(rankings [][]SearchHit, rrfK, limit int) []FusedHit {
	scores := map[string]float64{}

	for _, ranking := range rankings {
		for i, hit := range ranking {
			rank := i + 1
			scores[hit.ChunkID] += 1.0 / float64(rrfK+rank)
		}
	}

	fused := make([]FusedHit, 0, len(scores))
	for chunkID, score := range scores {
		fused = append(fused, FusedHit{ChunkID: chunkID, Score: score})
	}

	sort.Slice(fused, func(i, j int) bool {
		return fused[i].Score > fused[j].Score
	})

	if len(fused) > limit {
		return fused[:limit]
	}
	return fused
}
```

Why this matters: the query `E_AUTH_4031` is not a semantic concept. It is a literal lookup. The query `how do users recover a locked account` might not share words with the doc title `Reset MFA enrollment`. You need both kinds of memory.

## Beat 9: Metadata Filtering Is Not Optional

Metadata filters do two jobs.

They improve relevance by narrowing the search space.

They enforce security by preventing retrieval outside the caller's allowed scope.

Those are not the same job. The dangerous mistake is treating filters as "retrieval hints" the model may choose. Tenant, ACL, region, product, document lifecycle, and data classification are policy. The model does not get to relax them.

```go
type RetrievalPolicy struct {
	TenantID       string
	Visibility    []string
	Products      []string
	Regions       []string
	AsOfUnixEpoch int64
}

type Filter map[string]any

func CompileMandatoryFilter(policy RetrievalPolicy) Filter {
	return Filter{
		"tenant_id":  map[string]any{"$eq": policy.TenantID},
		"visibility": map[string]any{"$in": policy.Visibility},
		"product":    map[string]any{"$in": policy.Products},
		"region":     map[string]any{"$in": policy.Regions},
		"valid_from": map[string]any{"$lte": policy.AsOfUnixEpoch},
		"valid_to":   map[string]any{"$gt": policy.AsOfUnixEpoch},
		"deleted":    map[string]any{"$eq": false},
	}
}
```

A query rewrite may add optional filters like `doc_type = runbook`, but it must never remove mandatory filters.

The phrase to burn in: retrieval permissions must be monotonic. Every stage can narrow the allowed set. No stage can broaden it.

## Beat 10: Bi-Encoders Retrieve, Cross-Encoders Judge

A bi-encoder embeds the query and the document separately. It is fast enough to search millions of chunks.

```text
embed(query) -> vector
embed(chunk) -> vector
similarity(query_vector, chunk_vector)
```

A cross-encoder reads the query and chunk together. It is slower, but better at judging whether the chunk actually answers the query.

```text
score(query, chunk) -> relevance score
```

Use them in sequence.

```go
type ScoredHit struct {
	Hit   SearchHit
	Score float64
}

type Reranker interface {
	Score(ctx context.Context, query string, hits []SearchHit) ([]ScoredHit, error)
}

func RerankCandidates(
	ctx context.Context,
	query string,
	candidates []SearchHit,
	reranker Reranker,
	candidateLimit int,
	finalLimit int,
	minScore float64,
) ([]SearchHit, error) {
	if len(candidates) > candidateLimit {
		candidates = candidates[:candidateLimit]
	}

	pairs, err := reranker.Score(ctx, query, candidates)
	if err != nil {
		return nil, err
	}

	sort.Slice(pairs, func(i, j int) bool {
		return pairs[i].Score > pairs[j].Score
	})

	out := make([]SearchHit, 0, finalLimit)
	for _, pair := range pairs {
		if pair.Score < minScore {
			continue
		}
		hit := pair.Hit
		hit.Score = pair.Score
		out = append(out, hit)
		if len(out) == finalLimit {
			break
		}
	}
	return out, nil
}
```

The threshold is the real product decision. Without it, the system always passes something to the model. With it, the retrieval layer is allowed to say, "I do not have enough evidence."

Reranking is not free. Put it after cheap retrieval and before prompt assembly. Cache rerank results when the same query, filter, and index version recur.

## Beat 11: Query Rewriting Turns User Speech Into Search Work

Users ask questions in chat form. Search systems want retrieval form.

The user says:

```text
Why did checkout page get slow after the latest deploy?
```

The retrieval system may need several searches:

```text
checkout latency latest deploy
checkout page performance regression deployment
service:checkout incidents latency deploy
```

A query rewriter should preserve intent, generate retrieval-friendly alternatives, and extract filters. It must not invent facts.

```go
type QueryPlan struct {
	OriginalQuestion             string            `json:"original_question"`
	AnswerIntent                 string            `json:"answer_intent"`
	SemanticQueries              []string          `json:"semantic_queries"`
	LexicalQueries               []string          `json:"lexical_queries"`
	OptionalFilters              map[string]string `json:"optional_filters"`
	MustNotAnswerWithoutEvidence bool              `json:"must_not_answer_without_evidence"`
}

const QueryRewriteInstructions = `
Rewrite the user question into retrieval queries.
Preserve the user's intent.
Do not add facts not present in the user message or conversation context.
Extract optional filters only when explicit, such as product, service, region, date, or doc type.
Do not include tenant or visibility filters. The runtime supplies mandatory filters.
Return JSON matching QueryPlan.
`
```

Production query rewriting has two common failure modes.

One is over-broadening: the rewrite turns a specific question into a generic one, which retrieves popular but irrelevant docs.

The other is over-specifying: the rewrite invents a service name, version, or date, which filters out the answer.

Measure both. A query rewrite that looks smart in isolated examples can quietly reduce recall.

## Beat 12: Prompt Assembly Is Evidence Packaging

RAG is not done when retrieval returns chunks. The model still needs a tight answer contract.

The prompt should make the evidence boundary visible.

```text
You are answering from retrieved evidence only.

Rules:
1. Use only the evidence chunks below for factual claims.
2. Cite every factual claim with source ids like [S1].
3. If the evidence is insufficient, say what is missing.
4. Do not use general knowledge to fill gaps.
5. If sources conflict, state the conflict and cite both sides.

Question:
{{question}}

Evidence:
[S1] title={{title}} url={{url}} updated={{updated_at}}
{{chunk_text}}

[S2] title={{title}} url={{url}} updated={{updated_at}}
{{chunk_text}}
```

The instruction alone is not enough. The runtime should verify the answer after generation.

```go
var sourcePattern = regexp.MustCompile(`\[S(\d+)\]`)

func ValidateCitations(answer string, sourceCount int) (bool, []string) {
	var problems []string
	cited := map[int]struct{}{}

	for _, match := range sourcePattern.FindAllStringSubmatch(answer, -1) {
		n, err := strconv.Atoi(match[1])
		if err == nil {
			cited[n] = struct{}{}
		}
	}

	for sourceNumber := range cited {
		if sourceNumber < 1 || sourceNumber > sourceCount {
			problems = append(problems, fmt.Sprintf("citation S%d does not exist", sourceNumber))
		}
	}

	for _, line := range strings.Split(answer, "\n") {
		trimmed := strings.TrimSpace(line)
		lower := strings.ToLower(trimmed)
		if trimmed == "" ||
			strings.HasPrefix(lower, "i do not have") ||
			strings.HasPrefix(lower, "the evidence is insufficient") {
			continue
		}
		if !sourcePattern.MatchString(trimmed) {
			problems = append(problems, "one or more factual-looking lines have no citation")
			break
		}
	}

	return len(problems) == 0, problems
}
```

This validator is intentionally simple. Real systems use stronger claim extraction and entailment checks. But even a basic citation gate catches a surprising number of unsupported answers.

## Beat 13: Semantic Caching Caches Intent, Not Just Bytes

Semantic caching avoids repeating expensive retrieval and generation for repeated or near-duplicate questions.

Do not cache only on raw user text. These should share a cache entry:

```text
How do I rotate the API key for billing?
What is the billing API key rotation process?
billing service key rotation steps
```

But these must not share an entry if their policy differs:

```text
tenant=A, visibility=public
tenant=B, visibility=restricted
```

A safe cache key includes canonical intent, mandatory filters, index version, prompt version, model family, and tool surface version.

```go
func StableHash(value any) (string, error) {
	raw, err := json.Marshal(value)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:]), nil
}

func SemanticCacheKey(
	canonicalIntent string,
	mandatoryFilter Filter,
	indexVersion string,
	promptVersion string,
	modelFamily string,
	toolSurfaceVersion string,
) (string, error) {
	return StableHash(map[string]any{
		"intent":               strings.ToLower(strings.TrimSpace(canonicalIntent)),
		"filter":               mandatoryFilter,
		"index_version":        indexVersion,
		"prompt_version":       promptVersion,
		"model_family":         modelFamily,
		"tool_surface_version": toolSurfaceVersion,
	})
}
```

Cache the evidence set separately from the generated answer. When the answer style changes, you can reuse retrieval. When the index changes, invalidate evidence. When permissions change, the key changes.

The hard truth: a semantic cache that ignores permissions is a data leak with good latency.

## Beat 14: The Seven Prototypes

These are small prototypes you can build in order. Each prototype teaches one production concept and leaves behind a reusable component.

| # | Prototype | What It Proves | Output |
| --- | --- | --- | --- |
| 1 | Tool schema linter | Tool descriptions and schemas are production contracts | Fails bad names, missing descriptions, missing `additionalProperties: false` |
| 2 | Tool dispatcher | Model calls are proposals, runtime owns execution | Typed `ToolResult` for success and failure |
| 3 | Parallel tool runner | Multiple tools can fail independently | Partial failure matrix and retry policy |
| 4 | Chunk and index mini corpus | Chunking chooses the unit of truth | Chunk records with source metadata |
| 5 | Hybrid retrieval | BM25 and vectors catch different query classes | RRF-ranked candidates |
| 6 | Rerank and evidence gate | Precision needs a second-stage judge | Top evidence or `INSUFFICIENT_EVIDENCE` |
| 7 | End-to-end cited answer eval | "No hallucination" means measurable unsupported-claim rate | Eval report with recall, citation validity, refusal accuracy |

Prototype 1: lint the tool surface.

```go
func LintTool(tool map[string]any) []string {
	var problems []string

	name, _ := tool["name"].(string)
	if !strings.Contains(name, "_") {
		problems = append(problems, "tool name should use verb_noun style")
	}

	description, _ := tool["description"].(string)
	if len(strings.Fields(description)) < 20 {
		problems = append(problems, "description is too short for production routing")
	}

	params, _ := tool["parameters"].(map[string]any)
	if params["additionalProperties"] != false {
		problems = append(problems, "top-level parameters must set additionalProperties=false")
	}

	properties, _ := params["properties"].(map[string]any)
	for field, rawSpec := range properties {
		spec, _ := rawSpec.(map[string]any)
		if _, ok := spec["description"]; !ok {
			problems = append(problems, fmt.Sprintf("field %s is missing description", field))
		}
	}

	return problems
}
```

Prototype 2: dispatch a validated tool call. Use the `DispatchTool` function from Beat 4.

```go
func ExampleDispatchSearchDocs(ctx context.Context) ToolResult {
	product := "checkout"
	scope := UserScope{
		TenantID: "acme",
		Products: []string{"checkout", "billing"},
	}

	args := SearchDocsArgs{
		Query:   "checkout latency after deploy",
		TopK:    5,
		Product: &product,
		DocType: nil,
	}
	rawArgs, _ := json.Marshal(args)

	return DispatchTool(ctx, ToolCall{
		ID:            "call_1",
		Name:          "search_docs",
		ArgumentsJSON: string(rawArgs),
	}, scope)
}
```

Prototype 3: run independent tool calls with partial failures. The goal is not just speed. The goal is to make missing evidence explicit.

```go
func AnswerWithPartialResults(results []ToolResult) map[string]any {
	var evidence []map[string]any
	var failures []map[string]any

	for _, result := range results {
		if result.OK {
			evidence = append(evidence, result.Payload)
		} else {
			failures = append(failures, result.Payload)
		}
	}

	if len(evidence) == 0 {
		return map[string]any{
			"status":   "INSUFFICIENT_EVIDENCE",
			"reason":   "all evidence tools failed",
			"failures": failures,
		}
	}

	status := "OK"
	if len(failures) > 0 {
		status = "PARTIAL_EVIDENCE"
	}

	return map[string]any{
		"status":   status,
		"evidence": evidence,
		"failures": failures,
	}
}
```

Prototype 4: chunk a mini corpus and preserve metadata.

```go
type SourceDoc struct {
	SourceID string
	Title    string
	Text     string
	Metadata map[string]string
}

func BuildMiniCorpus() []Chunk {
	docs := []SourceDoc{
		{
			SourceID: "runbook:checkout-latency",
			Title:    "Checkout Latency Runbook",
			Text:     "# Symptoms\np95 rises after deploy.\n\n# Recovery\nRollback the release if error rate rises.",
			Metadata: map[string]string{
				"tenant_id":  "acme",
				"product":    "checkout",
				"visibility": "internal",
			},
		},
	}

	var allChunks []Chunk
	for _, doc := range docs {
		allChunks = append(allChunks, ChunkMarkdown(doc.SourceID, doc.Title, doc.Text, doc.Metadata)...)
	}
	return allChunks
}
```

Prototype 5: fuse BM25 and vector results.

```go
type Retriever interface {
	Search(ctx context.Context, query string, filter Filter, topK int) ([]SearchHit, error)
}

type ChunkStore interface {
	Get(ctx context.Context, chunkID string) (SearchHit, error)
}

func HybridSearch(
	ctx context.Context,
	query string,
	mandatoryFilter Filter,
	limit int,
	vectorIndex Retriever,
	bm25Index Retriever,
	chunkStore ChunkStore,
) ([]SearchHit, error) {
	vectorHits, err := vectorIndex.Search(ctx, query, mandatoryFilter, 100)
	if err != nil {
		return nil, err
	}

	bm25Hits, err := bm25Index.Search(ctx, query, mandatoryFilter, 100)
	if err != nil {
		return nil, err
	}

	fused := ReciprocalRankFusion([][]SearchHit{vectorHits, bm25Hits}, 60, limit)
	out := make([]SearchHit, 0, len(fused))
	for _, hit := range fused {
		chunk, err := chunkStore.Get(ctx, hit.ChunkID)
		if err != nil {
			return nil, err
		}
		out = append(out, chunk)
	}
	return out, nil
}
```

Prototype 6: rerank and gate.

```go
type EvidenceResult struct {
	Status   string      `json:"status"`
	Reason   string      `json:"reason,omitempty"`
	Evidence []SearchHit `json:"evidence"`
}

func RetrieveEvidence(
	ctx context.Context,
	query string,
	policy RetrievalPolicy,
	reranker Reranker,
	vectorIndex Retriever,
	bm25Index Retriever,
	chunkStore ChunkStore,
) (EvidenceResult, error) {
	mandatoryFilter := CompileMandatoryFilter(policy)
	candidates, err := HybridSearch(ctx, query, mandatoryFilter, 50, vectorIndex, bm25Index, chunkStore)
	if err != nil {
		return EvidenceResult{}, err
	}

	evidence, err := RerankCandidates(ctx, query, candidates, reranker, 50, 10, 0.45)
	if err != nil {
		return EvidenceResult{}, err
	}

	if len(evidence) < 2 {
		return EvidenceResult{
			Status:   "INSUFFICIENT_EVIDENCE",
			Reason:   "not enough high-confidence chunks after reranking",
			Evidence: evidence,
		}, nil
	}

	return EvidenceResult{Status: "OK", Evidence: evidence}, nil
}
```

Prototype 7: evaluate the whole thing.

```go
type EvalCase struct {
	Question          string
	Policy            RetrievalPolicy
	ExpectedSourceIDs map[string]struct{}
	ShouldAnswer      bool
}

type EvalRow struct {
	Question       string  `json:"question"`
	Status         string  `json:"status"`
	RecallAt10     float64 `json:"recall_at_10"`
	CorrectRefusal bool    `json:"correct_refusal"`
}

type EvalReport struct {
	Cases            []EvalRow `json:"cases"`
	MeanRecallAt10  float64   `json:"mean_recall_at_10"`
	RefusalAccuracy float64   `json:"refusal_accuracy"`
}

func RecallAtK(returned []SearchHit, expected map[string]struct{}, k int) float64 {
	if len(expected) == 0 {
		return 1.0
	}
	if len(returned) > k {
		returned = returned[:k]
	}

	matches := 0
	for _, hit := range returned {
		if _, ok := expected[hit.Metadata["source_id"]]; ok {
			matches++
		}
	}
	return float64(matches) / float64(len(expected))
}

func RunEval(
	ctx context.Context,
	cases []EvalCase,
	reranker Reranker,
	vectorIndex Retriever,
	bm25Index Retriever,
	chunkStore ChunkStore,
) (EvalReport, error) {
	rows := make([]EvalRow, 0, len(cases))

	for _, tc := range cases {
		result, err := RetrieveEvidence(ctx, tc.Question, tc.Policy, reranker, vectorIndex, bm25Index, chunkStore)
		if err != nil {
			return EvalReport{}, err
		}

		didRefuse := result.Status == "INSUFFICIENT_EVIDENCE"
		expectedRefusal := !tc.ShouldAnswer
		rows = append(rows, EvalRow{
			Question:       tc.Question,
			Status:         result.Status,
			RecallAt10:     RecallAtK(result.Evidence, tc.ExpectedSourceIDs, 10),
			CorrectRefusal: didRefuse == expectedRefusal,
		})
	}

	var recallSum float64
	var refusalCorrect int
	for _, row := range rows {
		recallSum += row.RecallAt10
		if row.CorrectRefusal {
			refusalCorrect++
		}
	}

	return EvalReport{
		Cases:           rows,
		MeanRecallAt10: recallSum / float64(len(rows)),
		RefusalAccuracy: float64(refusalCorrect) / float64(len(rows)),
	}, nil
}
```

Yes, this eval is small. That is the point. Start with 50 real questions, then 200, then 1000. Do not start with vibes.

## Beat 15: System Design - RAG Over 10M Docs With No Unsupported Answers

Restate the requirement more honestly.

Not "no hallucinations." That is not a testable system requirement.

Use this instead:

```text
For factual questions over the indexed corpus, the system must either:
1. answer using cited evidence that supports the claims, or
2. refuse with a clear explanation of what evidence is missing.

Unsupported factual claim rate must stay below an agreed threshold in evals and audits.
```

Now design for 10M docs.

### Scale Assumptions

Assume 10M source documents, average 2,000 tokens each. With 800-token chunks and overlap, expect roughly 40M to 60M chunks. Each chunk needs text storage, metadata, BM25 indexing, vector embedding, and source lineage.

This is not a toy vector database problem. It is a distributed search system with ML in the ranking path.

### Architecture

![Production RAG architecture](assets/tool-use-and-rag-production-week-1-session-2/production-rag-architecture.svg)

### Data Model

Each chunk should carry enough lineage to debug and cite.

```json
{
  "chunk_id": "doc_9812:section_4:chunk_2",
  "source_id": "doc_9812",
  "source_uri": "https://docs.example.com/runbooks/checkout-latency",
  "title": "Checkout Latency Runbook",
  "heading_path": "Recovery > Rollback decision",
  "text": "Rollback the release when p95 latency rises above...",
  "embedding_model": "embedding-model-v7",
  "index_version": "docs-2026-06-04-0003",
  "metadata": {
    "tenant_id": "acme",
    "product": "checkout",
    "region": "us",
    "visibility": "internal",
    "doc_type": "runbook",
    "updated_at": "2026-06-01T14:22:10Z",
    "valid_from": 1780294930,
    "valid_to": 4102444800,
    "deleted": false
  }
}
```

The `index_version` matters. Without it, you cannot explain why the same query answered differently yesterday.

### Retrieval Path

The hot path should have a budget.

| Stage | Target |
| --- | --- |
| Auth and policy compile | 5 to 20 ms |
| Query rewrite | 100 to 400 ms, cacheable |
| BM25 fanout | 50 to 150 ms |
| Vector fanout | 50 to 200 ms |
| Fusion and metadata filter | 10 to 50 ms |
| Cross-encoder rerank | 150 to 600 ms |
| Model answer | 500 to 3000 ms |

You can tune the numbers, but you need a budget. Without a budget, every component will spend "just a little more" until P99 becomes the product.

### Sharding

Shard by a combination of tenant, corpus family, and index version when possible. You want to avoid searching all 60M chunks when the user can only access 200K.

Use metadata prefilters when the vector store supports them efficiently. If not, use routing before search. Searching broad then filtering late is both expensive and dangerous because it creates pressure to let irrelevant candidates survive.

### Freshness

The ingestion pipeline should be incremental.

Each source update emits a document-change event. The indexer parses, chunks, embeds, writes new chunk records, marks old chunks as superseded, and publishes a new small index segment. Periodic compaction merges segments.

Deletions and permission changes need stricter handling than content updates. If a document becomes inaccessible, retrieval must stop returning it quickly. Do not hide behind eventual consistency for access control.

### Answer Contract

The answer service should never call the model with an empty evidence set for a factual corpus question.

Use an evidence gate before generation.

```go
func EvidenceGate(evidence []SearchHit, minChunks int, minScore float64) (bool, string) {
	if len(evidence) < minChunks {
		return false, "not enough evidence chunks"
	}

	var maxScore float64
	sourceIDs := map[string]struct{}{}
	for _, hit := range evidence {
		if hit.Score > maxScore {
			maxScore = hit.Score
		}
		sourceIDs[hit.Metadata["source_id"]] = struct{}{}
	}

	if maxScore < minScore {
		return false, "top evidence score below threshold"
	}
	if len(sourceIDs) == 1 && len(evidence) == 1 {
		return false, "single weak source is not enough for this answer class"
	}

	return true, "ok"
}
```

Different answer classes can have different gates. A simple "what is the timeout value" question may need one exact source. A root-cause answer may need incident timeline, deploy marker, metric evidence, and runbook support.

### Reducing Unsupported Answers

There are four layers.

| Layer | What It Prevents |
| --- | --- |
| Retrieval threshold | Low-relevance chunks entering the prompt |
| Prompt evidence contract | Model using prior knowledge as if it came from docs |
| Citation validation | Answers with claims not tied to sources |
| Claim verification | Cited claims that the source does not actually support |

Claim verification can be another model call or a smaller classifier. It checks `(claim, cited chunk)` pairs and returns `supported`, `contradicted`, or `not enough information`.

```go
type ClaimCheck struct {
	Claim          string   `json:"claim"`
	CitedSourceIDs []string `json:"cited_source_ids"`
	Verdict        string   `json:"verdict"` // supported, contradicted, or not_enough_information
	Explanation    string   `json:"explanation"`
}

type ClaimVerifier interface {
	Check(ctx context.Context, claim string, cited []SearchHit) (ClaimCheck, error)
}

func VerifyClaims(ctx context.Context, answer string, evidence []SearchHit, verifier ClaimVerifier) ([]ClaimCheck, error) {
	claims := ExtractFactualClaims(answer)
	checks := make([]ClaimCheck, 0, len(claims))

	for _, claim := range claims {
		cited := ResolveCitedChunks(claim, evidence)
		check, err := verifier.Check(ctx, claim, cited)
		if err != nil {
			return nil, err
		}
		checks = append(checks, check)
	}

	return checks, nil
}
```

Do not pretend this makes hallucination impossible. It reduces unsupported answers and gives you measurable failure modes.

### Observability

Trace one request across the full path.

```text
request_id
  user_scope_hash
  query_rewrite
  mandatory_filter_hash
  index_version
  bm25_top_ids
  vector_top_ids
  fused_top_ids
  reranked_top_ids
  evidence_gate_decision
  prompt_version
  model
  citations
  claim_check_verdicts
  final_status
```

If you cannot reconstruct why the system answered, you cannot operate it.

### Evals

You need at least five eval sets.

| Eval Set | Purpose |
| --- | --- |
| Known-answer questions | Measures retrieval recall and answer correctness |
| No-answer questions | Measures refusal behavior |
| Permission boundary questions | Measures tenant and visibility isolation |
| Literal lookup questions | Measures BM25 and metadata behavior |
| Stale-doc questions | Measures freshness and supersession |

Production RAG dies when teams only eval known-answer questions. No-answer and permission-boundary cases are where the real risk hides.

## Beat 16: What To Say In An Interview

A strong staff-level answer sounds like this.

"I would not frame this as making the model hallucination-free. I would frame it as building an evidence-grounded answer system. The model only answers after retrieval returns enough high-confidence, permission-safe evidence. The retriever uses hybrid search because vectors miss literals and BM25 misses paraphrase. We rerank with a cross-encoder, gate on evidence thresholds, assemble a prompt with source IDs, require citations, and post-validate claims. If the evidence is weak, the system refuses. At 10M docs, I would separate indexing and online retrieval, version indexes with embedding models, shard by access scope, track freshness and deletion semantics, and run evals for known-answer, no-answer, permission-boundary, literal, and stale-document cases."

That answer shows the real production shape. It also avoids the rookie claim that prompts alone can solve hallucination.

## Practice Prompts

Use these to test yourself.

1. Design a tool schema for `create_refund` that prevents accidental refunds and supports human approval.
2. Given three parallel tool calls where retrieval succeeds, SLO lookup times out, and incident lookup returns 403, what should the model be allowed to say?
3. A user searches for `ERR_CONN_POOL_72`, but vector retrieval returns generic networking docs. What retrieval layer is missing?
4. Your reranker improves precision but adds 700 ms P95. Where can you cache, truncate, or fall back?
5. A customer deletes a restricted document. What has to happen across chunk store, vector index, BM25 index, semantic cache, and answer cache?
6. The model cites a source, but the source does not support the claim. Which layer failed?
7. You changed embedding models and recall dropped. What migration step did you probably skip?

## References

- OpenAI Function Calling guide: `https://platform.openai.com/docs/guides/function-calling`
- OpenAI Retrieval guide: `https://platform.openai.com/docs/guides/retrieval`
- OpenAI File Search guide: `https://platform.openai.com/docs/guides/tools-file-search`
- Retrieval and reranking concepts to know next: BM25, reciprocal rank fusion, bi-encoders, cross-encoders, HNSW, learning-to-rank, claim verification, and retrieval evals.
