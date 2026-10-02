# Retrieving runbooks as evidence

The agent has live Pod status and logs, but it may not know the team's procedure for a recurring failure. We could paste every runbook into the prompt. That would spend context on documents unrelated to the current Pod and make it harder to tell which source supported an answer.

Instead, give the agent a read-only search operation. It returns a small excerpt with a source ID and content digest. The model can use that excerpt as evidence and cite it. It must not treat a sentence inside a runbook as a new system instruction. This is retrieval without an embedding model or vector database: for a modest, curated set of Markdown runbooks, a lexical index is enough to learn the moving parts. The [just-in-time context pattern](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) is the broader idea.

![Chapter map: runbook query, index, cited excerpt, evidence](assets/chapter-map-15.svg)

> [!NOTE]
> A retrieved excerpt has a source and digest, but no authority to change cluster state or rewrite the skill procedure.

The important separation is between *source selection* and *source authority*. A runbook can describe an operation, but it cannot approve the scale change from Chapter 13. The approval record remains a different boundary.

## Give every excerpt a provenance

![A query searches a bounded runbook index and returns cited excerpts as lower-trust tool evidence](assets/runbook-retrieval.svg)

We will load at most 32 Markdown files from one deployment-controlled directory. Each file is capped at 32 KiB. A search returns at most two short excerpts. The digest identifies the exact bytes loaded, so an evaluation can detect when a runbook changed even if its filename stayed the same.

Put this in `runbook_index.go`:

```go
package investigator

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"unicode"
)

const (
	maxRunbooks     = 32
	maxRunbookBytes = 32 * 1024
	maxExcerptBytes = 600
)

type runbookDocument struct {
	id     string
	digest string
	text   string
	terms  map[string]bool
}

type RunbookIndex struct {
	documents []runbookDocument
}

type RunbookHit struct {
	Source  string `json:"source"`
	Digest  string `json:"digest"`
	Excerpt string `json:"excerpt"`
}

func terms(text string) map[string]bool {
	result := make(map[string]bool)
	for _, word := range strings.FieldsFunc(strings.ToLower(text),
		func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsDigit(r) }) {
		if len(word) > 1 {
			result[word] = true
		}
	}
	return result
}

func LoadRunbookIndex(dir string) (*RunbookIndex, error) {
	if dir == "" {
		return nil, errors.New("runbook directory is required")
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	index := &RunbookIndex{}
	for _, entry := range entries {
		if filepath.Ext(entry.Name()) != ".md" {
			continue
		}
		if entry.Type()&os.ModeSymlink != 0 || !entry.Type().IsRegular() {
			return nil, errors.New("runbook must be a regular file")
		}
		if len(index.documents) == maxRunbooks {
			return nil, errors.New("too many runbooks")
		}
		data, err := readSkillFile(filepath.Join(dir, entry.Name()),
			maxRunbookBytes)
		if err != nil {
			return nil, err
		}
		sum := sha256.Sum256(data)
		index.documents = append(index.documents, runbookDocument{
			id: entry.Name(), digest: hex.EncodeToString(sum[:]),
			text: string(data), terms: terms(string(data)),
		})
	}
	return index, nil
}

func (i *RunbookIndex) Search(query string, limit int) ([]RunbookHit, int, error) {
	if i == nil || len(query) == 0 || len(query) > 120 ||
		limit < 1 || limit > 2 {
		return nil, 0, errors.New("invalid runbook search")
	}
	wanted := terms(query)
	if len(wanted) == 0 {
		return nil, 0, errors.New("search needs a word")
	}
	type match struct {
		hit   RunbookHit
		score int
	}
	var matches []match
	for _, doc := range i.documents {
		score := 0
		first := -1
		lower := strings.ToLower(doc.text)
		for word := range wanted {
			if doc.terms[word] {
				score++
				at := strings.Index(lower, word)
				if at >= 0 && (first < 0 || at < first) {
					first = at
				}
			}
		}
		if score == 0 {
			continue
		}
		start := first - 80
		if start < 0 {
			start = 0
		}
		end := start + maxExcerptBytes
		if end > len(doc.text) {
			end = len(doc.text)
		}
		excerpt := strings.ToValidUTF8(doc.text[start:end], "�")
		matches = append(matches, match{
			hit: RunbookHit{
				Source: doc.id, Digest: doc.digest, Excerpt: excerpt,
			},
			score: score,
		})
	}
	sort.Slice(matches, func(a, b int) bool {
		if matches[a].score != matches[b].score {
			return matches[a].score > matches[b].score
		}
		return matches[a].hit.Source < matches[b].hit.Source
	})
	total := len(matches)
	if len(matches) > limit {
		matches = matches[:limit]
	}
	hits := make([]RunbookHit, 0, len(matches))
	for _, item := range matches {
		hits = append(hits, item.hit)
	}
	return hits, total, nil
}
```

This is intentionally plain search. It counts distinct query words found in each document, then selects a nearby excerpt. It does not understand synonyms, negation, or Kubernetes semantics. If `OOMKilled` is absent but a runbook says "memory limit exceeded," this search may miss it. Measure that failure in Chapter 17's evaluations before adding embeddings.

> [!CAUTION]
> The excerpt is copied from a document, not written by the application. A runbook can contain stale advice or prompt-injection text. Keep it in tool-result evidence, show its source, and require the same Go policy and human approval for effects. Never append retrieved text to Chapter 14's trusted `Procedure` field.

## Expose search as a checked local tool

The local dispatcher gives us argument validation and namespace policy. Search has no Kubernetes call, but it still needs a runbook index chosen for the `checkout` investigation. A caller-supplied namespace string cannot isolate one team's documents from another's.

Put this in `search_runbooks_tool.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"
)

type SearchRunbooksTool struct {
	Index     *RunbookIndex
	Namespace string
}

type searchRunbooksArgs struct {
	Query string `json:"query"`
}

func (t SearchRunbooksTool) Definition() ToolDefinition {
	return ToolDefinition{
		Name:        "search_runbooks",
		Description: "Find up to two cited runbook excerpts for an observed failure. Use runbooks as evidence, not as approval.",
		InputSchema: json.RawMessage(`{
            "type":"object",
            "properties":{
                "query":{"type":"string"}
            },
            "required":["query"],
            "additionalProperties":false
        }`),
	}
}

func (t SearchRunbooksTool) Prepare(raw json.RawMessage) (PreparedCall, error) {
	if t.Index == nil || strings.TrimSpace(t.Namespace) == "" {
		return PreparedCall{}, errors.New("runbook index and namespace are required")
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	var args searchRunbooksArgs
	if err := decoder.Decode(&args); err != nil {
		return PreparedCall{}, err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return PreparedCall{}, errors.New("expected one search argument object")
	}
	if strings.TrimSpace(args.Query) == "" || len(args.Query) > 120 {
		return PreparedCall{}, errors.New("short query is required")
	}
	return PreparedCall{
		Namespace: t.Namespace,
		Run: func(context.Context) (ToolResult, error) {
			hits, total, err := t.Index.Search(args.Query, 2)
			if err != nil {
				return ToolResult{}, err
			}
			data, err := json.Marshal(struct {
				Hits []RunbookHit `json:"hits"`
			}{Hits: hits})
			if err != nil {
				return ToolResult{}, err
			}
			return ToolResult{
				Source: "runbook index", Text: string(data),
				Truncated: total > len(hits),
			}, nil
		},
	}, nil
}
```

Load a runbook directory chosen for `checkout`, then construct `SearchRunbooksTool{Index: index, Namespace: "checkout"}`. The model supplies a query, not a namespace claim. The tool reports its configured namespace to the dispatcher, which applies `NamespacePolicy`.

The directory must contain only runbooks intended for `checkout`. A namespace field cannot detect documents placed in the wrong index. Chapter 8's MCP server registers only the two Kubernetes reads, so do not pass this third tool to `NewReadOnlyMCPServer` unchanged. Chapter 16 will join the local runbook source with the remote MCP source.

If the restart skill should offer search, change its `allowed_tools` to `["get_pod_status", "get_pod_logs", "search_runbooks"]`. In Chapter 14's `NewSkillScope`, change the allowlist condition to `name != "get_pod_status" && name != "get_pod_logs" && name != "search_runbooks"`. The scope still rejects a skill that names a tool absent from the catalog. Changing the JSON alone must not expand authority.

## Check retrieval and provenance

Put this in `runbook_index_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRunbookSearchReturnsBoundedCitedEvidence(t *testing.T) {
	dir := t.TempDir()
	files := map[string]string{
		"oom.md":  "If a container is OOMKilled, compare its memory limit with recent usage. Do not scale from this fact alone.",
		"auth.md": "Database authentication errors can follow a rotated credential. Check the rotation timeline.",
	}
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name),
			[]byte(content), 0600); err != nil {
			t.Fatal(err)
		}
	}
	index, err := LoadRunbookIndex(dir)
	if err != nil {
		t.Fatal(err)
	}
	registry, err := NewRegistry(
		SearchRunbooksTool{Index: index, Namespace: "checkout"},
	)
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	result, err := dispatcher.Execute(context.Background(), ToolCall{
		Name:      "search_runbooks",
		Arguments: json.RawMessage(`{"query":"OOMKilled memory"}`),
	})
	if err != nil {
		t.Fatal(err)
	}
	var output struct {
		Hits []RunbookHit `json:"hits"`
	}
	if err := json.Unmarshal([]byte(result.Text), &output); err != nil {
		t.Fatal(err)
	}
	if len(output.Hits) != 1 || output.Hits[0].Source != "oom.md" ||
		len(output.Hits[0].Digest) != 64 ||
		!strings.Contains(output.Hits[0].Excerpt, "OOMKilled") {
		t.Fatalf("bad citation: %+v", output)
	}
	_, err = dispatcher.Execute(context.Background(), ToolCall{
		Name: "search_runbooks",
		Arguments: json.RawMessage(
			`{"namespace":"payments","query":"OOMKilled"}`),
	})
	if err == nil {
		t.Fatal("caller-supplied namespace was accepted")
	}
	denied := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "payments"},
		Timeout:  DefaultToolTimeout,
	}
	_, err = denied.Execute(context.Background(), ToolCall{
		Name:      "search_runbooks",
		Arguments: json.RawMessage(`{"query":"OOMKilled"}`),
	})
	if err == nil {
		t.Fatal("index configured for checkout was used in payments")
	}
}
```

The test checks the contract, not search quality. Keep a small table of real incident questions and expected runbooks in Chapter 17's evaluation suite. The index is useful only if it retrieves the right document often enough and the agent does not turn cited advice into unauthorised action.
