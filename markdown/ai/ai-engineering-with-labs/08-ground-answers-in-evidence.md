# 08. Ground an incident answer in saved evidence

The [skill lesson](07-package-pod-triage-as-a-skill.md) can report a saved pod event, but its runbook is still a single known document. Suppose we have dozens of runbooks. The user asks, “Why could this workload not be placed when compute capacity ran out?” Which runbook should the agent read, and what may it safely say afterward?

We will answer that with a small Go program. It needs no framework or database. The [complete lab](assets/ground-answers-in-evidence/lab/) runs offline for the first two search modes; the third mode calls the OpenAI embeddings API if you provide a key. The Markdown shows the logic that matters, so you can follow it without opening the files.

![Saved runbooks pass through search and relevance checks before they appear beside a saved event in a cited report](assets/ground-answers-in-evidence/retrieval-boundary.svg)

## Store the source, its scope, and its ID together

We have one saved observation: event `e1` says `payments/checkout-1` had `FailedScheduling: Insufficient cpu`. A runbook can suggest a check, but it cannot tell us whether the pod is still pending. Keep those two kinds of evidence separate.

The lab starts with three short documents. Here is the shape and the CPU entry, excerpted from [`retrieval.go`](assets/ground-answers-in-evidence/lab/retrieval.go):

```go
type Document struct {
    ID        string
    Scope     string
    AppliesTo string
    Text      string
    NextCheck string
    ToyVector []float64
}

var corpus = []Document{
    {
        ID:        "runbook-cpu",
        Scope:     "payments",
        AppliesTo: "FailedScheduling",
        Text:      "FailedScheduling Insufficient cpu: compare the pod CPU request with eligible nodes' allocatable and requested CPU.",
        NextCheck: "Compare the pod CPU request with eligible nodes' allocatable and requested CPU.",
        ToyVector: []float64{1, 0},
    },
    // The lab includes image-pull and authentication runbooks here.
}
```

`ID` gives us something stable to cite. `Scope` says which namespace may see this document. `AppliesTo` is an explicit link to an event reason; search rank alone cannot establish that link. `Text` is what search reads. `NextCheck` is saved guidance, not a claim about the current cluster. The full corpus also has an image-pull runbook in `payments` and an authentication runbook in `identity`.

The first gate filters by scope **before** search or an external embedding call:

```go
func visibleDocs(scope string, docs []Document) []Document {
    var out []Document
    for _, doc := range docs {
        if doc.Scope == scope {
            out = append(out, doc)
        }
    }
    return out
}
```

Here the scope is fixed to `payments` for the exercise. In a service, it must come from the authenticated caller's authorization, never from a namespace the model guessed. Sending all documents to a model or embedding service and filtering the answer afterward would already have crossed the data boundary.

## Keyword search finds shared words

Start with the most direct search. Lowercase the query and each document, split on nonletters, remove a few common words, and count shared terms. The runnable function also sorts by score and breaks ties by document ID:

```go
func keywordSearch(query string, docs []Document, limit int) []Hit {
    queryTerms := terms(query)
    var hits []Hit
    for _, doc := range docs {
        count := 0
        docTerms := terms(doc.Text)
        for term := range queryTerms {
            if docTerms[term] {
                count++
            }
        }
        if count > 0 {
            hits = append(hits, Hit{Doc: doc, Score: float64(count)})
        }
    }
    sortHits(hits)
    return take(hits, limit)
}
```

Run it from the repository root:

```bash
cd markdown/ai/ai-engineering/assets/ground-answers-in-evidence/lab
go run . -mode=keyword
```

The default query is `workload placement blocked by compute capacity`. The CPU document says `FailedScheduling Insufficient cpu`. There is no meaningful word overlap, so the result is:

```text
retrieved: none
Saved event [e1] for payments/checkout-1 reports FailedScheduling: Insufficient cpu. No retrieved runbook supports a next check; more evidence is needed.
```

Try an exact phrase:

```bash
go run . -mode=keyword -query='FailedScheduling Insufficient cpu'
```

Now `runbook-cpu` is found. Keyword search is useful when operators use exact error names, status codes, or resource names. This miss gives us a reason to try meaning-based retrieval; it is not a reason to replace every keyword search with vectors.

## Vector search ranks directions in a shared space

A vector is a list of numbers. Search compares a query vector with each document vector. In this **hand-written geometry exercise**, we put CPU along one axis and image pulls along another:

```text
CPU runbook       [1.0, 0.0]
Image runbook     [0.0, 1.0]
Query             [0.9, 0.1]
```

These coordinates were chosen by us. They are **not embeddings** and do not prove that Go understood the text. They let you see the ranking mechanism without an API key.

Cosine similarity compares direction. The essential calculation in [`retrieval.go`](assets/ground-answers-in-evidence/lab/retrieval.go) is:

```go
dot += query[i] * document[i]
queryLength += query[i] * query[i]
documentLength += document[i] * document[i]

score := dot / (math.Sqrt(queryLength) * math.Sqrt(documentLength))
```

The complete `cosine` function checks equal dimensions, zero vectors, `NaN`, and infinity before dividing. `vectorSearch` scores each visible document, sorts by score, and returns the top one. This is an **in-memory linear scan**: with two allowed documents, we calculate two similarities. A vector database can store vectors and find candidates efficiently when the corpus is large; it does not create embeddings or decide whether a retrieved passage proves a claim.

```bash
go run . -mode=toy
```

```text
retrieved: runbook-cpu score=0.994
Saved event [e1] for payments/checkout-1 reports FailedScheduling: Insufficient cpu. Runbook [runbook-cpu] suggests: Compare the pod CPU request with eligible nodes' allocatable and requested CPU. The runbook is guidance, not a current cluster observation.
```

The `0.994` is closeness between the two hand-written directions. It is not a 99.4% probability that the diagnosis is true.

## An embedding model supplies vectors for real text

To search actual prose by meaning, send the **allowed** document texts and the query to the same embedding model. The model returns one vector per input. The [OpenAI embeddings guide](https://developers.openai.com/api/docs/guides/embeddings) documents `POST /v1/embeddings`, the `input` array, `text-embedding-3-small`, and float vectors.

The request built by [`embedding.go`](assets/ground-answers-in-evidence/lab/embedding.go) has this shape:

```json
{
  "model": "text-embedding-3-small",
  "input": [
    "FailedScheduling Insufficient cpu: compare the pod CPU request ...",
    "ImagePullBackOff: inspect the image name ...",
    "workload placement blocked by compute capacity"
  ],
  "encoding_format": "float"
}
```

These are the HTTP steps in [`Embed`](assets/ground-answers-in-evidence/lab/embedding.go). The full function also checks empty input, HTTP status, the returned model and count, duplicate indexes, and vector dimensions:

```go
// Excerpt from EmbeddingClient.Embed; see the linked file for the full function.
body, err := json.Marshal(struct {
    Model          string   `json:"model"`
    Input          []string `json:"input"`
    EncodingFormat string   `json:"encoding_format"`
}{embeddingModel, texts, "float"})
if err != nil { return nil, err }

req, err := http.NewRequestWithContext(ctx, http.MethodPost,
    "https://api.openai.com/v1/embeddings", bytes.NewReader(body))
if err != nil { return nil, err }
req.Header.Set("Authorization", "Bearer "+apiKey)
req.Header.Set("Content-Type", "application/json")

resp, err := httpClient.Do(req)
if err != nil { return nil, err }
defer resp.Body.Close()
if resp.StatusCode != http.StatusOK {
    return nil, fmt.Errorf("embedding API returned HTTP %d", resp.StatusCode)
}
// Decode data[index].embedding, then verify every input has one vector.
```

The CLI batches the two visible runbooks followed by the query. It uses each returned `index` to put vectors back in input order, then calls the same `vectorSearch` function as the toy mode. Neither a language model answer nor a vector database is involved in this step.

The wiring in [`main.go`](assets/ground-answers-in-evidence/lab/main.go) is short enough to trace. The last vector belongs to the query because we appended the query last; the preceding vectors line up with `visible`:

```go
visible := visibleDocs(event.Namespace, corpus)
texts := make([]string, 0, len(visible)+1)
for _, doc := range visible {
    texts = append(texts, doc.Text)
}
texts = append(texts, query)

vectors, embedErr := client.Embed(ctx, texts)
if embedErr != nil { log.Fatal(embedErr) }
hits, err = vectorSearch(
    vectors[len(vectors)-1], visible, vectors[:len(visible)], 1,
)
```

The embedding response includes an `index` for each input. The client reorders returned items by that index before this slice operation. Otherwise a provider response in a different item order could pair the CPU text with the image vector.

If you have an API key, run:

```bash
export OPENAI_API_KEY='your-key-here'
go run . -mode=openai
```

This sends the saved runbook texts and query to the API and may incur usage charges. The result ranking is a model output, so inspect it; the lab does not promise that this query will always select the CPU runbook. No key is needed for the keyword mode, toy mode, or tests.

For a persistent corpus, the two paths would be separate:

```text
Indexing:     source document → authorized chunk → embedding → store {ID, scope, text, model version, vector}
Request time: caller scope → query embedding → filtered search → evidence checks → report
```

If you change the embedding model or dimension, rebuild the stored document vectors before comparing them with new query vectors. A vector database would replace the in-memory scan and provide filtered indexing; the source IDs and authorization checks still belong to the application design.

## A retrieved hit must pass a second check

The nearest document may be irrelevant. A runbook from `identity` must not appear in a `payments` answer. An image-pull runbook must not justify advice for `FailedScheduling`. The lab's final function checks both conditions before using the `NextCheck` field:

```go
func report(event Event, hits []Hit) string {
    observed := fmt.Sprintf("Saved event [%s] for %s/%s reports %s: %s.",
        event.ID, event.Namespace, event.Pod, event.Reason, event.Message)
    for _, hit := range hits {
        if hit.Doc.Scope == event.Namespace && hit.Doc.AppliesTo == event.Reason {
            return observed + fmt.Sprintf(
                " Runbook [%s] suggests: %s The runbook is guidance, not a current cluster observation.",
                hit.Doc.ID, hit.Doc.NextCheck)
        }
    }
    return observed + " No retrieved runbook supports a next check; more evidence is needed."
}
```

The report is deliberately assembled by Go here. That makes the evidence rule easy to see: `e1` supports the observation, while `runbook-cpu` supports only a suggested read-only check. When a model writes the prose later, require it to cite source IDs and validate that each ID was actually retrieved. ID validation alone cannot prove that a sentence accurately reflects its source; human review or a more focused claim check is still needed for consequential decisions.

This also explains why retrieval and grounding are different. Search finds candidates. The application decides whether a candidate is visible and applicable. Only then may it appear in the answer. A high similarity score is useful for ranking, never authorization or proof.

## Run the checks and change one failure at a time

From the lab directory:

```bash
go test ./...
go vet ./...
```

The [tests](assets/ground-answers-in-evidence/lab/retrieval_test.go) cover the keyword miss, exact keyword hit, namespace filter, toy vector rank, refusal to use an unrelated runbook, and the embeddings HTTP request and response using an in-process transport. They do not call OpenAI. The [GitHub Actions workflow](assets/ground-answers-in-evidence/lab/.github/workflows/verify.yml) runs the same test and vet commands when the lab is copied into its own repository.

Try two changes: first, add a synonym such as “capacity” to the CPU runbook and observe that the default keyword query starts to match. Second, change the saved event reason to `ImagePullBackOff` while leaving the toy query vector pointed at CPU. Search still retrieves CPU, but `report` refuses to use that runbook as guidance. Those are different failures: one in retrieval, one in evidence selection.

The next lesson can feed this checked evidence into the model call from the earlier labs, then measure whether generated claims remain supported across a set of incident fixtures.
