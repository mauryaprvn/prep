package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
	"unicode"
)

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
	TenantID   string
	Visibility []string
	Products   []string
}

type Handler func(ctx context.Context, args any, scope UserScope) ToolResult

type ToolSpec struct {
	NewArgs  func() any
	Handler  Handler
	ReadOnly bool
	Timeout  time.Duration
}

type ToolRegistry struct {
	tools map[string]ToolSpec
}

func NewToolRegistry() *ToolRegistry {
	return &ToolRegistry{tools: map[string]ToolSpec{}}
}

func (r *ToolRegistry) Register(name string, spec ToolSpec) {
	if _, exists := r.tools[name]; exists {
		panic("duplicate tool: " + name)
	}
	r.tools[name] = spec
}

func (r *ToolRegistry) Dispatch(ctx context.Context, call ToolCall, scope UserScope) ToolResult {
	spec, ok := r.tools[call.Name]
	if !ok {
		return failure(call.ID, "unknown_tool", call.Name)
	}

	args := spec.NewArgs()
	dec := json.NewDecoder(strings.NewReader(call.ArgumentsJSON))
	dec.DisallowUnknownFields()
	if err := dec.Decode(args); err != nil {
		return failure(call.ID, "invalid_arguments", err.Error())
	}
	if v, ok := args.(interface{ Validate() error }); ok {
		if err := v.Validate(); err != nil {
			return failure(call.ID, "invalid_arguments", err.Error())
		}
	}

	toolCtx, cancel := context.WithTimeout(ctx, spec.Timeout)
	defer cancel()

	return spec.Handler(toolCtx, args, scope)
}

func failure(callID, code, detail string) ToolResult {
	return ToolResult{
		ToolCallID: callID,
		OK:         false,
		Payload: map[string]any{
			"error":  code,
			"detail": detail,
		},
	}
}

type SearchDocsArgs struct {
	Query   string  `json:"query"`
	TopK    int     `json:"top_k"`
	Product *string `json:"product"`
}

func (a *SearchDocsArgs) Validate() error {
	if len(strings.TrimSpace(a.Query)) < 2 {
		return fmt.Errorf("query must not be empty")
	}
	if a.TopK == 0 {
		a.TopK = 5
	}
	if a.TopK < 1 || a.TopK > 10 {
		return fmt.Errorf("top_k must be between 1 and 10")
	}
	return nil
}

type SourceDoc struct {
	SourceID string
	Title    string
	Text     string
	Metadata map[string]string
}

type Chunk struct {
	ChunkID     string            `json:"chunk_id"`
	SourceID    string            `json:"source_id"`
	Title       string            `json:"title"`
	HeadingPath string            `json:"heading_path"`
	Text        string            `json:"text"`
	Metadata    map[string]string `json:"metadata"`
}

type SearchHit struct {
	ChunkID  string            `json:"chunk_id"`
	Score    float64           `json:"score"`
	Text     string            `json:"text"`
	Metadata map[string]string `json:"metadata"`
}

type Retriever interface {
	Search(ctx context.Context, query string, policy RetrievalPolicy, topK int) ([]SearchHit, error)
}

type RetrievalPolicy struct {
	TenantID    string
	Visibility  map[string]struct{}
	Products    map[string]struct{}
	ProductHint *string
}

func CompilePolicy(scope UserScope, args SearchDocsArgs) RetrievalPolicy {
	return RetrievalPolicy{
		TenantID:    scope.TenantID,
		Visibility:  set(scope.Visibility),
		Products:    set(scope.Products),
		ProductHint: args.Product,
	}
}

func set(values []string) map[string]struct{} {
	out := map[string]struct{}{}
	for _, value := range values {
		out[value] = struct{}{}
	}
	return out
}

func (p RetrievalPolicy) Allows(chunk Chunk) bool {
	if chunk.Metadata["tenant_id"] != p.TenantID {
		return false
	}
	if _, ok := p.Visibility[chunk.Metadata["visibility"]]; !ok {
		return false
	}
	if _, ok := p.Products[chunk.Metadata["product"]]; !ok {
		return false
	}
	if p.ProductHint != nil && chunk.Metadata["product"] != *p.ProductHint {
		return false
	}
	return true
}

type LexicalRetriever struct {
	chunks []Chunk
}

func (r LexicalRetriever) Search(ctx context.Context, query string, policy RetrievalPolicy, topK int) ([]SearchHit, error) {
	queryTerms := termCounts(query)
	var hits []SearchHit

	for _, chunk := range r.chunks {
		if !policy.Allows(chunk) {
			continue
		}
		score := bm25Lite(queryTerms, termCounts(chunk.Title+" "+chunk.HeadingPath+" "+chunk.Text))
		if score > 0 {
			hits = append(hits, hitFromChunk(chunk, score))
		}
	}

	sortHits(hits)
	return limitHits(hits, topK), nil
}

type SemanticRetriever struct {
	chunks []Chunk
}

func (r SemanticRetriever) Search(ctx context.Context, query string, policy RetrievalPolicy, topK int) ([]SearchHit, error) {
	queryTerms := expandTerms(tokens(query))
	var hits []SearchHit

	for _, chunk := range r.chunks {
		if !policy.Allows(chunk) {
			continue
		}
		docTerms := expandTerms(tokens(chunk.Title + " " + chunk.HeadingPath + " " + chunk.Text))
		score := jaccard(queryTerms, docTerms)
		if score > 0 {
			hits = append(hits, hitFromChunk(chunk, score))
		}
	}

	sortHits(hits)
	return limitHits(hits, topK), nil
}

type Reranker struct{}

func (Reranker) Score(ctx context.Context, query string, hits []SearchHit) ([]SearchHit, error) {
	queryTerms := expandTerms(tokens(query))
	scored := make([]SearchHit, 0, len(hits))

	for _, hit := range hits {
		docTerms := expandTerms(tokens(hit.Text))
		overlap := jaccard(queryTerms, docTerms)
		exactBoost := 0.0
		if strings.Contains(strings.ToLower(hit.Text), strings.ToLower(query)) {
			exactBoost = 0.5
		}
		hit.Score = overlap + exactBoost
		scored = append(scored, hit)
	}

	sortHits(scored)
	return scored, nil
}

type FusedHit struct {
	ChunkID string
	Score   float64
}

func ReciprocalRankFusion(rankings [][]SearchHit, rrfK, limit int) []FusedHit {
	scores := map[string]float64{}
	for _, ranking := range rankings {
		for i, hit := range ranking {
			scores[hit.ChunkID] += 1.0 / float64(rrfK+i+1)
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

type Assistant struct {
	chunks    map[string]SearchHit
	lexical   Retriever
	semantic  Retriever
	reranker  Reranker
	minScore  float64
	minChunks int
}

func NewAssistant(chunks []Chunk) Assistant {
	hitMap := map[string]SearchHit{}
	for _, chunk := range chunks {
		hitMap[chunk.ChunkID] = hitFromChunk(chunk, 0)
	}
	return Assistant{
		chunks:    hitMap,
		lexical:   LexicalRetriever{chunks: chunks},
		semantic:  SemanticRetriever{chunks: chunks},
		reranker:  Reranker{},
		minScore:  0.12,
		minChunks: 1,
	}
}

func (a Assistant) SearchDocsTool(ctx context.Context, rawArgs any, scope UserScope) ToolResult {
	args := rawArgs.(*SearchDocsArgs)
	policy := CompilePolicy(scope, *args)

	lexicalHits, err := a.lexical.Search(ctx, args.Query, policy, 20)
	if err != nil {
		return failure("search_docs", "lexical_failed", err.Error())
	}
	semanticHits, err := a.semantic.Search(ctx, args.Query, policy, 20)
	if err != nil {
		return failure("search_docs", "semantic_failed", err.Error())
	}

	fused := ReciprocalRankFusion([][]SearchHit{lexicalHits, semanticHits}, 60, 20)
	candidates := make([]SearchHit, 0, len(fused))
	for _, fusedHit := range fused {
		candidates = append(candidates, a.chunks[fusedHit.ChunkID])
	}

	reranked, err := a.reranker.Score(ctx, args.Query, candidates)
	if err != nil {
		return failure("search_docs", "rerank_failed", err.Error())
	}
	if len(reranked) > args.TopK {
		reranked = reranked[:args.TopK]
	}

	ok, reason := EvidenceGate(reranked, a.minChunks, a.minScore)
	if !ok {
		return ToolResult{
			ToolCallID: "search_docs",
			OK:         true,
			Payload: map[string]any{
				"status": "INSUFFICIENT_EVIDENCE",
				"reason": reason,
				"hits":   []SearchHit{},
			},
		}
	}

	return ToolResult{
		ToolCallID: "search_docs",
		OK:         true,
		Payload: map[string]any{
			"status": "OK",
			"hits":   reranked,
		},
	}
}

func EvidenceGate(hits []SearchHit, minChunks int, minScore float64) (bool, string) {
	if len(hits) < minChunks {
		return false, "not enough evidence chunks"
	}
	if hits[0].Score < minScore {
		return false, "top evidence score below threshold"
	}
	return true, "ok"
}

func BuildAnswer(question string, hits []SearchHit) string {
	if len(hits) == 0 {
		return "I do not have enough evidence in the accessible docs to answer that."
	}

	var b strings.Builder
	fmt.Fprintf(&b, "Question: %s\n\n", question)
	fmt.Fprintf(&b, "Answer from retrieved evidence:\n")
	for i, hit := range hits {
		fmt.Fprintf(&b, "- %s [S%d]\n", firstSentence(hit.Text), i+1)
	}
	fmt.Fprintf(&b, "\nSources:\n")
	for i, hit := range hits {
		fmt.Fprintf(&b, "[S%d] %s, %s\n", i+1, hit.Metadata["source_id"], hit.Metadata["heading_path"])
	}
	return b.String()
}

func main() {
	ctx := context.Background()
	docs := []SourceDoc{
		{
			SourceID: "runbook:checkout-latency",
			Title:    "Checkout Latency Runbook",
			Text: "# Symptoms\np95 latency rises after deploy.\n\n" +
				"# Recovery\nRollback the latest release if p95 latency and error rate rise together. " +
				"Compare deploy markers with service logs before declaring root cause.",
			Metadata: map[string]string{
				"tenant_id":  "acme",
				"visibility": "internal",
				"product":    "checkout",
			},
		},
		{
			SourceID: "guide:billing-key-rotation",
			Title:    "Billing API Key Rotation",
			Text:     "# Rotation\nCreate a pending key, deploy it to billing workers, verify traffic, then revoke the old key.",
			Metadata: map[string]string{
				"tenant_id":  "acme",
				"visibility": "internal",
				"product":    "billing",
			},
		},
	}

	chunks := ChunkDocs(docs)
	assistant := NewAssistant(chunks)

	registry := NewToolRegistry()
	registry.Register("search_docs", ToolSpec{
		NewArgs:  func() any { return &SearchDocsArgs{} },
		Handler:  assistant.SearchDocsTool,
		ReadOnly: true,
		Timeout:  2 * time.Second,
	})

	scope := UserScope{
		TenantID:   "acme",
		Visibility: []string{"public", "internal"},
		Products:   []string{"checkout", "billing"},
	}

	question := "How do I recover checkout latency after a deploy?"
	product := "checkout"
	call := ToolCall{
		ID:   "call_1",
		Name: "search_docs",
		ArgumentsJSON: mustJSON(SearchDocsArgs{
			Query:   question,
			TopK:    3,
			Product: &product,
		}),
	}

	result := registry.Dispatch(ctx, call, scope)
	printJSON("tool result", result)

	hits := decodeHits(result.Payload["hits"])
	fmt.Println()
	fmt.Println(BuildAnswer(question, hits))
}

func ChunkDocs(docs []SourceDoc) []Chunk {
	var chunks []Chunk
	for _, doc := range docs {
		sections := SplitMarkdownSections(doc.Text)
		for sectionNumber, section := range sections {
			chunks = append(chunks, Chunk{
				ChunkID:     fmt.Sprintf("%s:%d", doc.SourceID, sectionNumber),
				SourceID:    doc.SourceID,
				Title:       doc.Title,
				HeadingPath: section.HeadingPath,
				Text:        doc.Title + "\n" + section.HeadingPath + "\n\n" + section.Body,
				Metadata: merge(doc.Metadata, map[string]string{
					"source_id":    doc.SourceID,
					"heading_path": section.HeadingPath,
				}),
			})
		}
	}
	return chunks
}

type MarkdownSection struct {
	HeadingPath string
	Body        string
}

func SplitMarkdownSections(markdown string) []MarkdownSection {
	var sections []MarkdownSection
	current := MarkdownSection{HeadingPath: "Overview"}

	for _, line := range strings.Split(markdown, "\n") {
		if strings.HasPrefix(line, "#") {
			if strings.TrimSpace(current.Body) != "" {
				sections = append(sections, current)
			}
			current = MarkdownSection{
				HeadingPath: strings.TrimSpace(strings.TrimLeft(line, "#")),
			}
			continue
		}
		current.Body += line + "\n"
	}
	if strings.TrimSpace(current.Body) != "" {
		sections = append(sections, current)
	}
	return sections
}

func hitFromChunk(chunk Chunk, score float64) SearchHit {
	return SearchHit{
		ChunkID:  chunk.ChunkID,
		Score:    score,
		Text:     chunk.Text,
		Metadata: chunk.Metadata,
	}
}

func bm25Lite(query, doc map[string]int) float64 {
	var score float64
	for term, qCount := range query {
		dCount := doc[term]
		if dCount == 0 {
			continue
		}
		score += math.Sqrt(float64(qCount * dCount))
	}
	return score
}

func termCounts(text string) map[string]int {
	counts := map[string]int{}
	for _, token := range tokens(text) {
		counts[token]++
	}
	return counts
}

func tokens(text string) []string {
	parts := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r) && r != '_'
	})
	out := make([]string, 0, len(parts))
	for _, part := range parts {
		if len(part) > 1 {
			out = append(out, part)
		}
	}
	return out
}

func expandTerms(in []string) map[string]struct{} {
	synonyms := map[string][]string{
		"slow":    {"latency", "p95", "performance"},
		"recover": {"recovery", "rollback", "restore"},
		"deploy":  {"release", "deployment"},
		"key":     {"token", "secret"},
	}

	out := map[string]struct{}{}
	for _, term := range in {
		out[term] = struct{}{}
		for _, synonym := range synonyms[term] {
			out[synonym] = struct{}{}
		}
	}
	return out
}

func jaccard(a, b map[string]struct{}) float64 {
	if len(a) == 0 || len(b) == 0 {
		return 0
	}
	var intersection int
	for term := range a {
		if _, ok := b[term]; ok {
			intersection++
		}
	}
	union := len(a) + len(b) - intersection
	return float64(intersection) / float64(union)
}

func sortHits(hits []SearchHit) {
	sort.Slice(hits, func(i, j int) bool {
		return hits[i].Score > hits[j].Score
	})
}

func limitHits(hits []SearchHit, topK int) []SearchHit {
	if len(hits) > topK {
		return hits[:topK]
	}
	return hits
}

func decodeHits(value any) []SearchHit {
	hits, _ := value.([]SearchHit)
	return hits
}

func firstSentence(text string) string {
	text = strings.ReplaceAll(text, "\n", " ")
	if idx := strings.Index(text, "."); idx >= 0 {
		return strings.TrimSpace(text[:idx+1])
	}
	return strings.TrimSpace(text)
}

func merge(left, right map[string]string) map[string]string {
	out := map[string]string{}
	for key, value := range left {
		out[key] = value
	}
	for key, value := range right {
		out[key] = value
	}
	return out
}

func mustJSON(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return string(raw)
}

func printJSON(label string, value any) {
	raw, _ := json.MarshalIndent(value, "", "  ")
	fmt.Printf("%s:\n%s\n", label, raw)
}
