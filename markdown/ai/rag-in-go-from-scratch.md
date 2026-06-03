# RAG In Go From Scratch (With A Real Vector DB)

> The fourth build rung. `rag-retrieval-augmented-generation.md` is the **architecture** of RAG — chunking, hybrid search, reranking, evals, failure modes. This is the **runnable** version: a complete, dependency-free Go pipeline that embeds a corpus, retrieves by cosine similarity, applies a relevance threshold, and answers with citations — then swaps the in-memory store for **pgvector** or **Qdrant** by changing one line. Calibrated for a backend engineer with an OpenAI API key. Read the architecture doc for the *why*; read this to make it run.

## RAG In One Loop

RAG is the bet that *proximity in embedding space is close enough to relevance* (`embeddings-and-vector-retrieval.md`). Operationally it is **two pipelines** sharing one vector store:

```text
   INGEST (offline, once per corpus change)
   docs ──chunk──▶ chunks ──embed──▶ vectors ──store──▶ [ vector store ]

   QUERY (per question)
   question ──embed──▶ qvec ──search──▶ top-k ──threshold──▶ kept chunks
                                                                  │
                                            assemble prompt ◀─────┘
                                                  │
                                            generate ──▶ answer with [citations]
```

The model never sees your corpus. It sees the *handful of chunks* retrieval decided were closest, wrapped in a prompt that says "answer using only this." Everything that makes RAG good or bad happens in the retrieve-and-threshold step — which is why the vector store is a first-class concern, not a detail.

## Prerequisites

- **Go 1.21 or newer.**
- **An OpenAI API key**: `export OPENAI_API_KEY=sk-...`. This note uses OpenAI for *both* embeddings (`text-embedding-3-small`) and generation, so one key does everything. (Anthropic has no first-party embeddings API; pair Claude with Voyage or OpenAI embeddings.)
- **Standard library only** for the core. The pgvector adapter adds two small modules; the Qdrant adapter is stdlib too.

## The Store Is A Seam

The single most useful design move is to put retrieval behind an interface. Under ~1M vectors a brute-force flat scan is the right answer (`vector-search-internals.md`); past that you move to a real ANN database. If both satisfy the same `Store`, that migration is a one-line change.

```go
type Hit struct {
	ID    string
	Text  string
	Score float32
}

type Store interface {
	Add(ctx context.Context, id, text string, vec []float32) error
	Search(ctx context.Context, vec []float32, k int) ([]Hit, error)
}
```

The core program below implements `FlatStore` (in-memory). The *Talk To A Real Vector DB* section implements `PgVectorStore` and `QdrantStore` against the same interface.

## The Complete Program

`go.mod`:

```text
module rag

go 1.21
```

`main.go`:

```go
// Command rag is a minimal, dependency-free RAG pipeline in Go. It embeds a
// small corpus into an in-memory vector store, retrieves the chunks closest to
// a question, applies a relevance threshold, and asks an OpenAI model to answer
// using only those chunks — with citations.
//
//	export OPENAI_API_KEY=sk-...
//	go run . "how do I increase the pod memory limit on checkout?"
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"sort"
	"strings"
	"time"
)

// ---------- the corpus (stand-in for your runbooks/docs) ----------

var corpus = map[string]string{
	"runbook-mem":   "To increase the memory limit of a deployment, edit the deployment and raise resources.limits.memory. For the checkout service run: kubectl -n shop edit deployment checkout, then set resources.limits.memory to the new value such as 1Gi and save. The pods roll automatically.",
	"runbook-cpu":   "To change the CPU request of a pod, edit resources.requests.cpu on the deployment. CPU is compressible; throttling shows up as high cpu.cfs_throttled_seconds rather than OOMKills.",
	"runbook-leak":  "Diagnosing a memory leak in a JVM workload: capture a heap dump with jmap, compare retained sets over time, and look for collections that only grow. Raising the limit hides a leak; it does not fix it.",
	"runbook-quota": "Namespace resource quotas cap the total requests and limits across all pods in a namespace. If a deployment cannot schedule after a limit change, check whether the namespace ResourceQuota for limits.memory has room.",
}

// ---------- the vector store interface ----------

type Hit struct {
	ID    string
	Text  string
	Score float32
}

// Store is the seam between RAG and the vector database. FlatStore below is the
// in-memory implementation; the pgvector and Qdrant adapters in the doc are
// drop-in replacements that satisfy the same interface.
type Store interface {
	Add(ctx context.Context, id, text string, vec []float32) error
	Search(ctx context.Context, vec []float32, k int) ([]Hit, error)
}

// ---------- FlatStore: brute-force cosine, the right answer under ~1M vectors ----------

type FlatStore struct {
	ids   []string
	texts []string
	vecs  [][]float32
}

func (s *FlatStore) Add(_ context.Context, id, text string, vec []float32) error {
	s.ids = append(s.ids, id)
	s.texts = append(s.texts, text)
	s.vecs = append(s.vecs, vec)
	return nil
}

func (s *FlatStore) Search(_ context.Context, q []float32, k int) ([]Hit, error) {
	hits := make([]Hit, len(s.ids))
	for i := range s.ids {
		hits[i] = Hit{ID: s.ids[i], Text: s.texts[i], Score: cosine(q, s.vecs[i])}
	}
	sort.Slice(hits, func(i, j int) bool { return hits[i].Score > hits[j].Score })
	if len(hits) > k {
		hits = hits[:k]
	}
	return hits, nil
}

func cosine(a, b []float32) float32 {
	var dot, na, nb float64
	for i := range a {
		dot += float64(a[i]) * float64(b[i])
		na += float64(a[i]) * float64(a[i])
		nb += float64(b[i]) * float64(b[i])
	}
	if na == 0 || nb == 0 {
		return 0
	}
	return float32(dot / (math.Sqrt(na) * math.Sqrt(nb)))
}

// ---------- OpenAI calls (embeddings + chat), raw HTTP ----------

const (
	embedModel = "text-embedding-3-small"
	chatModel  = "gpt-4o"
	embedURL   = "https://api.openai.com/v1/embeddings"
	chatURL    = "https://api.openai.com/v1/chat/completions"
)

func chatModelName() string {
	if m := os.Getenv("OPENAI_MODEL"); m != "" {
		return m
	}
	return chatModel
}

func postJSON(ctx context.Context, url, apiKey string, reqBody, out any) error {
	body, _ := json.Marshal(reqBody)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+apiKey)
	req.Header.Set("Content-Type", "application/json")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	var e struct {
		Error *struct {
			Type    string `json:"type"`
			Message string `json:"message"`
		} `json:"error"`
	}
	_ = json.Unmarshal(raw, &e)
	if e.Error != nil {
		return fmt.Errorf("api error (%s): %s", e.Error.Type, e.Error.Message)
	}
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("status %d: %s", resp.StatusCode, raw)
	}
	return json.Unmarshal(raw, out)
}

func embed(ctx context.Context, apiKey string, inputs []string) ([][]float32, error) {
	var out struct {
		Data []struct {
			Embedding []float32 `json:"embedding"`
			Index     int       `json:"index"`
		} `json:"data"`
	}
	if err := postJSON(ctx, embedURL, apiKey, map[string]any{"model": embedModel, "input": inputs}, &out); err != nil {
		return nil, err
	}
	vecs := make([][]float32, len(inputs))
	for _, d := range out.Data {
		vecs[d.Index] = d.Embedding // honor the index; response order is not guaranteed
	}
	return vecs, nil
}

func generate(ctx context.Context, apiKey, system, user string) (string, int, error) {
	var out struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
		Usage struct {
			TotalTokens int `json:"total_tokens"`
		} `json:"usage"`
	}
	req := map[string]any{
		"model": chatModelName(),
		"messages": []map[string]string{
			{"role": "system", "content": system},
			{"role": "user", "content": user},
		},
		"max_completion_tokens": 600,
	}
	if err := postJSON(ctx, chatURL, apiKey, req, &out); err != nil {
		return "", 0, err
	}
	if len(out.Choices) == 0 {
		return "", 0, fmt.Errorf("no choices in response")
	}
	return out.Choices[0].Message.Content, out.Usage.TotalTokens, nil
}

// ---------- chunking ----------

func chunk(text string, size, overlap int) []string {
	words := strings.Fields(text)
	if len(words) <= size {
		return []string{text}
	}
	var chunks []string
	for start := 0; start < len(words); start += size - overlap {
		end := start + size
		if end > len(words) {
			end = len(words)
		}
		chunks = append(chunks, strings.Join(words[start:end], " "))
		if end == len(words) {
			break
		}
	}
	return chunks
}

// ---------- the two pipelines: ingest and answer ----------

const (
	topK      = 3
	threshold = 0.30 // cosine floor. TUNE on a labeled set — there is no universal value.
)

func ingest(ctx context.Context, apiKey string, store Store) error {
	ids := make([]string, 0, len(corpus))
	for id := range corpus {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		chunks := chunk(corpus[id], 120, 20)
		vecs, err := embed(ctx, apiKey, chunks)
		if err != nil {
			return err
		}
		for i, c := range chunks {
			chunkID := id
			if len(chunks) > 1 {
				chunkID = fmt.Sprintf("%s#%d", id, i)
			}
			if err := store.Add(ctx, chunkID, c, vecs[i]); err != nil {
				return err
			}
		}
	}
	return nil
}

func answer(ctx context.Context, apiKey string, store Store, question string) (string, error) {
	qvec, err := embed(ctx, apiKey, []string{question})
	if err != nil {
		return "", err
	}
	hits, err := store.Search(ctx, qvec[0], topK)
	if err != nil {
		return "", err
	}

	// The index always returns k. WE decide "no match" with the threshold.
	var kept []Hit
	for _, h := range hits {
		fmt.Printf("  candidate %-14s score=%.3f\n", h.ID, h.Score)
		if h.Score >= threshold {
			kept = append(kept, h)
		}
	}
	if len(kept) == 0 {
		return "I don't have documentation that answers that.", nil // the reinstated NOT_FOUND
	}

	var ctxBlock strings.Builder
	for _, h := range kept {
		fmt.Fprintf(&ctxBlock, "[%s] %s\n\n", h.ID, h.Text)
	}
	system := "Answer the question using ONLY the context. Cite the sources you " +
		"use as [id]. If the context does not contain the answer, say you don't know."
	user := fmt.Sprintf("Context:\n%s\nQuestion: %s", ctxBlock.String(), question)

	out, tokens, err := generate(ctx, apiKey, system, user)
	if err != nil {
		return "", err
	}
	fmt.Printf("  generated in %d tokens\n", tokens)
	return out, nil
}

func main() {
	apiKey := os.Getenv("OPENAI_API_KEY")
	if apiKey == "" {
		fmt.Fprintln(os.Stderr, "set OPENAI_API_KEY first: export OPENAI_API_KEY=sk-...")
		os.Exit(1)
	}
	question := "How do I increase the pod memory limit on the checkout deployment?"
	if len(os.Args) > 1 {
		question = strings.Join(os.Args[1:], " ")
	}

	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()

	store := &FlatStore{}
	fmt.Println("ingesting corpus...")
	if err := ingest(ctx, apiKey, store); err != nil {
		fmt.Fprintln(os.Stderr, "ingest:", err)
		os.Exit(1)
	}

	fmt.Printf("\nyou: %s\n", question)
	ans, err := answer(ctx, apiKey, store, question)
	if err != nil {
		fmt.Fprintln(os.Stderr, "answer:", err)
		os.Exit(1)
	}
	fmt.Printf("\nassistant: %s\n", ans)
}
```

## Run It

```bash
mkdir my-rag && cd my-rag
# create go.mod and main.go from the listing above
export OPENAI_API_KEY=sk-...
go run .
```

Illustrative output (the exact scores depend on the embedding model and corpus — measure yours):

```text
ingesting corpus...

you: How do I increase the pod memory limit on the checkout deployment?
  candidate runbook-mem    score=0.621
  candidate runbook-quota  score=0.343
  candidate runbook-cpu    score=0.299
  generated in 412 tokens

assistant: Run `kubectl -n shop edit deployment checkout` and set
resources.limits.memory to the new value (for example 1Gi); the pods roll
automatically. [runbook-mem]
```

Read the candidate list closely — it is the whole lesson. The right runbook scored highest. A distractor (`runbook-quota`) cleared the 0.30 threshold and was handed to the model anyway; a closer distractor (`runbook-cpu`) fell just under and was dropped. The model still answered correctly because it was told to cite only what it used. That gap between *"retrieval returned it"* and *"it answers the question"* is exactly the precision problem `embeddings-and-vector-retrieval.md` is about.

## The Threshold Is The "No"

A vector index always returns `k` results — it has no concept of "no match" (`vector-search-internals.md`, Part 3). The `threshold` constant is where your retrieval layer *reinstates* the `NOT_FOUND` the index refuses to give. Ask the program something off-corpus:

```bash
go run . "what is the company holiday schedule?"
```

Every candidate scores below 0.30, `kept` is empty, and the program returns *"I don't have documentation that answers that"* instead of letting the model confabulate from irrelevant chunks. Three disciplines from the architecture docs apply directly:

- **There is no universal θ.** `0.30` is a placeholder. Cosine scores are not calibrated across embedding models; tune θ on a labeled set of real `(query, relevant-ids)` pairs and re-tune when the corpus or query mix drifts.
- **Lowering `topK` does not improve precision.** It returns fewer results, not better ones. The threshold (and, in production, a reranker) is the precision lever.
- **The labeled set is also your eval.** The same pairs you tune θ on are what you regress against when you change the embedding model or chunker (`evals.md`).

## Talk To A Real Vector DB

`FlatStore` is correct until it isn't — brute force is `O(N)` per query, fine to ~1M vectors, painful beyond. Past that you move to a database with an ANN index. Because both satisfy `Store`, the swap in `main` is one line:

```go
store := &FlatStore{}        // before
store := mustQdrant(ctx)     // after — everything else is unchanged
```

### Option A — Postgres + pgvector

The default when your ops story already includes Postgres (`rag-retrieval-augmented-generation.md`). Run one and create the schema:

```bash
docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=pw pgvector/pgvector:pg16
```

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE chunks (id text PRIMARY KEY, content text, embedding vector(1536));
CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops);
```

The adapter (two small modules; pin a `pgvector-go` compatible with your Go toolchain — `v0.2.2` works on Go 1.21, the latest needs Go 1.25+):

```bash
go get github.com/lib/pq github.com/pgvector/pgvector-go@v0.2.2
```

```go
package main

import (
	"context"
	"database/sql"

	_ "github.com/lib/pq"
	"github.com/pgvector/pgvector-go"
)

// PgVectorStore stores chunks in Postgres with the pgvector extension.
type PgVectorStore struct {
	DB *sql.DB
}

func (s *PgVectorStore) Add(ctx context.Context, id, text string, vec []float32) error {
	_, err := s.DB.ExecContext(ctx,
		`INSERT INTO chunks (id, content, embedding) VALUES ($1, $2, $3)
		 ON CONFLICT (id) DO UPDATE SET content = $2, embedding = $3`,
		id, text, pgvector.NewVector(vec))
	return err
}

func (s *PgVectorStore) Search(ctx context.Context, vec []float32, k int) ([]Hit, error) {
	// <=> is cosine DISTANCE; 1 - distance is cosine SIMILARITY.
	rows, err := s.DB.QueryContext(ctx,
		`SELECT id, content, 1 - (embedding <=> $1) AS score
		   FROM chunks
		  ORDER BY embedding <=> $1
		  LIMIT $2`,
		pgvector.NewVector(vec), k)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var hits []Hit
	for rows.Next() {
		var h Hit
		if err := rows.Scan(&h.ID, &h.Text, &h.Score); err != nil {
			return nil, err
		}
		hits = append(hits, h)
	}
	return hits, rows.Err()
}
```

The `<=>` operator is the whole trick: pgvector's cosine-distance operator, backed by the HNSW index you created. `1 - distance` converts to the similarity score the threshold expects.

### Option B — Qdrant

A purpose-built vector database when you outgrow pgvector's latency at tens of millions of vectors. Its REST API means the adapter is **stdlib only** — no driver:

```bash
docker run -d -p 6333:6333 qdrant/qdrant
```

```go
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
)

// QdrantStore talks to Qdrant over its REST API using only the standard library.
type QdrantStore struct {
	BaseURL    string // e.g. http://localhost:6333
	Collection string
	nextID     uint64
}

func (s *QdrantStore) do(ctx context.Context, method, path string, body, out any) error {
	var rdr io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rdr = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, s.BaseURL+path, rdr)
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode/100 != 2 {
		return fmt.Errorf("qdrant %s %s -> %d: %s", method, path, resp.StatusCode, raw)
	}
	if out != nil {
		return json.Unmarshal(raw, out)
	}
	return nil
}

// EnsureCollection creates the collection (call once before ingesting).
func (s *QdrantStore) EnsureCollection(ctx context.Context, dim int) error {
	return s.do(ctx, http.MethodPut, "/collections/"+s.Collection, map[string]any{
		"vectors": map[string]any{"size": dim, "distance": "Cosine"},
	}, nil)
}

func (s *QdrantStore) Add(ctx context.Context, id, text string, vec []float32) error {
	s.nextID++ // Qdrant point ids must be uint or UUID; keep the doc id in the payload
	return s.do(ctx, http.MethodPut, "/collections/"+s.Collection+"/points", map[string]any{
		"points": []map[string]any{{
			"id":      s.nextID,
			"vector":  vec,
			"payload": map[string]any{"doc_id": id, "text": text},
		}},
	}, nil)
}

func (s *QdrantStore) Search(ctx context.Context, vec []float32, k int) ([]Hit, error) {
	var out struct {
		Result []struct {
			Score   float32 `json:"score"`
			Payload struct {
				DocID string `json:"doc_id"`
				Text  string `json:"text"`
			} `json:"payload"`
		} `json:"result"`
	}
	err := s.do(ctx, http.MethodPost, "/collections/"+s.Collection+"/points/search", map[string]any{
		"vector":       vec,
		"limit":        k,
		"with_payload": true,
	}, &out)
	if err != nil {
		return nil, err
	}
	hits := make([]Hit, 0, len(out.Result))
	for _, r := range out.Result {
		hits = append(hits, Hit{ID: r.Payload.DocID, Text: r.Payload.Text, Score: r.Score})
	}
	return hits, nil
}
```

Both satisfy `Store`, so `ingest` and `answer` do not change a line. That is the payoff of the seam: **the vector database is a deployment decision, not a rewrite** — exactly the `flat → IVF/HNSW → purpose-built` progression from `vector-search-internals.md`, expressed as three interchangeable types.

## RAG As An Agent Tool

Classic RAG (above) always retrieves. The agentic variant lets the *model* decide when to search by exposing retrieval as a tool — which plugs straight into `build-your-first-agent-in-go.md`:

```go
// Register alongside the agent's other tools. The handler IS retrieval.
register("search_docs",
	"Search the runbook corpus for passages relevant to a query. "+
		"Returns the top matches with their ids for citation.",
	json.RawMessage(`{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}`),
	func(ctx context.Context, input json.RawMessage) (string, error) {
		var a struct{ Query string `json:"query"` }
		if err := json.Unmarshal(input, &a); err != nil {
			return "", err
		}
		qvec, err := embed(ctx, apiKey, []string{a.Query})
		if err != nil {
			return "", err
		}
		hits, err := store.Search(ctx, qvec[0], topK) // any Store: flat, pgvector, Qdrant
		if err != nil {
			return "", err
		}
		var b strings.Builder
		for _, h := range hits {
			if h.Score >= threshold {
				fmt.Fprintf(&b, "[%s] %s\n", h.ID, h.Text)
			}
		}
		if b.Len() == 0 {
			return "NO_RESULTS", nil // let the model say it doesn't know
		}
		return b.String(), nil
	})
```

Now the model retrieves only when it judges it needs to, can search more than once with refined queries, and threads citations through a multi-step answer. The retrieval contract — top-k, threshold, `NO_RESULTS` — is identical; only *who pulls the trigger* changed.

## What This Skips (On Purpose)

The runnable spine deliberately omits the parts the architecture doc covers in depth. Each is where naive RAG dies in production:

- **Real chunking.** The word-window chunker is a placeholder. Boundary-aware, structure-aware chunking is *the* highest-leverage RAG lever — `rag-retrieval-augmented-generation.md`, "Chunking Is Where Naive RAG Dies."
- **Hybrid retrieval.** Pure vector misses literal matches (error codes, SKUs, function names). Production runs BM25 + vector fused with RRF — `embeddings-and-vector-retrieval.md`.
- **Reranking.** A cross-encoder over the top-50 is the biggest precision win after the threshold — `vector-search-internals.md`, Part 3.
- **Metadata filtering.** `WHERE tenant_id = $1` alongside the vector search is non-negotiable for multi-tenant corpora — and a cross-tenant leak is a P0.
- **Embedding operations.** Batching and rate limits on the embed API, and the blue/green re-embed when you change the embedding model (every stored vector is invalidated) — `embeddings-and-vector-retrieval.md`.
- **Persistence and evals.** `FlatStore` dies with the process; a real store persists. And RAG without evals is vibes — `evals.md`.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `rag-retrieval-augmented-generation.md` | The full architecture: chunking, hybrid, reranking, prompt assembly, failure modes, evals. |
| `build-your-first-agent-in-go.md` | The agent the `search_docs` tool plugs into. |
| `system-design/ai-foundations/embeddings-and-vector-retrieval.md` | Why the index never says "no", and the embedding-model-as-schema discipline. |
| `system-design/ai-foundations/vector-search-internals.md` | Cosine vs L2, flat/IVF/HNSW/PQ, threshold and reranker mechanics. |
| `system-design/ai-foundations/context-window-economics.md` | The retrieved chunks are the RAG slot; top-k × chunk-size is real token budget. |
