package main

import (
	"context"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"time"
)

type Incident struct {
	ID        string
	Service   string
	Severity  string
	Symptoms  []string
	Signals   map[string]string
	StartedAt time.Time
}

type MemoryItem struct {
	ID         string            `json:"id"`
	Kind       string            `json:"kind"`
	Text       string            `json:"text"`
	Importance int               `json:"importance"`
	Metadata   map[string]string `json:"metadata"`
}

type WorkingMemory struct {
	BudgetWords int
	Items       []MemoryItem
}

func (m *WorkingMemory) Add(item MemoryItem) {
	m.Items = append(m.Items, item)
	m.trim()
}

func (m *WorkingMemory) trim() {
	sort.SliceStable(m.Items, func(i, j int) bool {
		return m.Items[i].Importance > m.Items[j].Importance
	})
	for m.words() > m.BudgetWords && len(m.Items) > 0 {
		m.Items = m.Items[:len(m.Items)-1]
	}
}

func (m WorkingMemory) words() int {
	total := 0
	for _, item := range m.Items {
		total += len(strings.Fields(item.Text))
	}
	return total
}

type DurableMemory struct {
	items []MemoryItem
}

func (m *DurableMemory) Write(item MemoryItem) {
	m.items = append(m.items, item)
}

func (m DurableMemory) Search(service string, limit int) []MemoryItem {
	var hits []MemoryItem
	for _, item := range m.items {
		if item.Metadata["service"] == service {
			hits = append(hits, item)
		}
	}
	if len(hits) > limit {
		return hits[:limit]
	}
	return hits
}

type AgentOutput struct {
	Agent    string   `json:"agent"`
	Summary  string   `json:"summary"`
	Evidence []string `json:"evidence"`
	Risks    []string `json:"risks,omitempty"`
}

type RemediationPlan struct {
	IncidentID string   `json:"incident_id"`
	Service    string   `json:"service"`
	Action     string   `json:"action"`
	Reason     string   `json:"reason"`
	Evidence   []string `json:"evidence"`
	Risks      []string `json:"risks"`
	NeedsHuman bool     `json:"needs_human"`
}

type Critique struct {
	Approved bool     `json:"approved"`
	Problems []string `json:"problems,omitempty"`
}

type Orchestrator struct {
	memory DurableMemory
}

func (o *Orchestrator) HandleIncident(ctx context.Context, incident Incident) RemediationPlan {
	working := WorkingMemory{BudgetWords: 90}
	working.Add(MemoryItem{
		ID:         "incident",
		Kind:       "incident",
		Text:       incidentSummary(incident),
		Importance: 100,
		Metadata:   map[string]string{"service": incident.Service},
	})

	for _, past := range o.memory.Search(incident.Service, 3) {
		working.Add(past)
	}

	triage := TriageSpecialist(ctx, incident)
	working.Add(agentMemory(triage, incident.Service, 90))

	runbook := RunbookSpecialist(ctx, incident)
	working.Add(agentMemory(runbook, incident.Service, 80))

	draft := RemediationSpecialist(ctx, incident, working)
	critique := Critic(ctx, draft, working)
	final := Refiner(ctx, draft, critique)

	o.memory.Write(MemoryItem{
		ID:         "resolution:" + incident.ID,
		Kind:       "episode_summary",
		Text:       summarizeResolution(final),
		Importance: 70,
		Metadata: map[string]string{
			"service":  incident.Service,
			"incident": incident.ID,
		},
	})

	return final
}

func TriageSpecialist(ctx context.Context, incident Incident) AgentOutput {
	blastRadius := "single service"
	if incident.Signals["error_rate"] == "high" {
		blastRadius = "customer-visible"
	}
	return AgentOutput{
		Agent:   "triage",
		Summary: fmt.Sprintf("%s is %s with %s blast radius", incident.Service, incident.Severity, blastRadius),
		Evidence: []string{
			"symptoms: " + strings.Join(incident.Symptoms, ", "),
			"error_rate=" + incident.Signals["error_rate"],
			"p95_latency=" + incident.Signals["p95_latency"],
		},
	}
}

func RunbookSpecialist(ctx context.Context, incident Incident) AgentOutput {
	if incident.Service == "checkout" && incident.Signals["recent_deploy"] == "true" {
		return AgentOutput{
			Agent:   "runbook",
			Summary: "checkout latency runbook recommends rollback when p95 latency and error rate rise after deploy",
			Evidence: []string{
				"runbook:checkout-latency#rollback",
				"condition: recent deploy plus latency and errors",
			},
			Risks: []string{"rollback may drop in-flight sessions"},
		}
	}
	return AgentOutput{
		Agent:    "runbook",
		Summary:  "no exact runbook match found",
		Evidence: []string{},
		Risks:    []string{"weak runbook evidence"},
	}
}

func RemediationSpecialist(ctx context.Context, incident Incident, memory WorkingMemory) RemediationPlan {
	needsHuman := incident.Severity == "sev2" || incident.Severity == "sev1"
	return RemediationPlan{
		IncidentID: incident.ID,
		Service:    incident.Service,
		Action:     "rollback latest checkout deployment",
		Reason:     "recent deploy, elevated p95 latency, and elevated error rate match the checkout rollback runbook",
		Evidence: []string{
			"signal:p95_latency=" + incident.Signals["p95_latency"],
			"signal:error_rate=" + incident.Signals["error_rate"],
			"signal:recent_deploy=" + incident.Signals["recent_deploy"],
			"memory_words=" + fmt.Sprint(memory.words()),
		},
		Risks:      []string{"verify database migrations are backward compatible before rollback"},
		NeedsHuman: needsHuman,
	}
}

func Critic(ctx context.Context, plan RemediationPlan, memory WorkingMemory) Critique {
	var problems []string
	if len(plan.Evidence) < 3 {
		problems = append(problems, "not enough evidence")
	}
	if !contains(plan.Evidence, "signal:recent_deploy=true") {
		problems = append(problems, "rollback plan lacks deploy evidence")
	}
	if plan.Service == "checkout" && !containsText(plan.Risks, "database") {
		problems = append(problems, "rollback risk should mention database compatibility")
	}
	return Critique{
		Approved: len(problems) == 0,
		Problems: problems,
	}
}

func Refiner(ctx context.Context, plan RemediationPlan, critique Critique) RemediationPlan {
	if critique.Approved {
		return plan
	}
	plan.Action = "pause automation and ask on-call to verify rollback preconditions"
	plan.Reason = "critic blocked automatic rollback: " + strings.Join(critique.Problems, "; ")
	plan.NeedsHuman = true
	plan.Risks = append(plan.Risks, critique.Problems...)
	return plan
}

func main() {
	ctx := context.Background()
	orchestrator := Orchestrator{}
	orchestrator.memory.Write(MemoryItem{
		ID:         "past:checkout:rollback",
		Kind:       "episode_summary",
		Text:       "Previous checkout latency incident resolved by rollback after deploy marker matched error spike.",
		Importance: 60,
		Metadata:   map[string]string{"service": "checkout"},
	})

	incident := Incident{
		ID:       "INC-42",
		Service:  "checkout",
		Severity: "sev2",
		Symptoms: []string{
			"p95 latency above SLO",
			"HTTP 500s increased",
			"started five minutes after deploy",
		},
		Signals: map[string]string{
			"p95_latency":   "1800ms",
			"error_rate":    "high",
			"recent_deploy": "true",
		},
		StartedAt: time.Now().Add(-12 * time.Minute),
	}

	plan := orchestrator.HandleIncident(ctx, incident)
	printJSON(plan)
}

func agentMemory(out AgentOutput, service string, importance int) MemoryItem {
	return MemoryItem{
		ID:         out.Agent,
		Kind:       "agent_output",
		Text:       out.Summary + " Evidence: " + strings.Join(out.Evidence, "; "),
		Importance: importance,
		Metadata:   map[string]string{"service": service, "agent": out.Agent},
	}
}

func incidentSummary(incident Incident) string {
	return fmt.Sprintf(
		"%s %s incident: %s. Signals: %v",
		incident.Severity,
		incident.Service,
		strings.Join(incident.Symptoms, "; "),
		incident.Signals,
	)
}

func summarizeResolution(plan RemediationPlan) string {
	return fmt.Sprintf(
		"Incident %s action=%q needs_human=%v reason=%s",
		plan.IncidentID,
		plan.Action,
		plan.NeedsHuman,
		plan.Reason,
	)
}

func contains(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}

func containsText(values []string, target string) bool {
	for _, value := range values {
		if strings.Contains(strings.ToLower(value), strings.ToLower(target)) {
			return true
		}
	}
	return false
}

func printJSON(value any) {
	raw, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		panic(err)
	}
	fmt.Println(string(raw))
}
