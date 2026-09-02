package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

type Lab struct {
	Root string
}

type Observation struct {
	Step string `json:"step"`
	Text string `json:"text"`
	At   string `json:"at"`
}

type PlanStep struct {
	ID     string `json:"id"`
	Title  string `json:"title"`
	Status string `json:"status"`
}

type Checkpoint struct {
	RunID        string        `json:"run_id"`
	Goal         string        `json:"goal"`
	CurrentStep  int           `json:"current_step"`
	Plan         []PlanStep    `json:"plan"`
	Observations []Observation `json:"observations"`
	Done         bool          `json:"done"`
	WaitingOn    string        `json:"waiting_on,omitempty"`
	UpdatedAt    string        `json:"updated_at"`
}

type Trace struct {
	Thought     string
	Action      string
	Observation string
}

func main() {
	args := os.Args[1:]
	if len(args) == 0 {
		usage()
		return
	}

	var modes []string
	approve := false
	reset := false
	for _, arg := range args {
		switch arg {
		case "--approve":
			approve = true
		case "--reset":
			reset = true
		default:
			modes = append(modes, arg)
		}
	}
	if len(modes) == 0 {
		usage()
		return
	}

	cwd, err := os.Getwd()
	die(err)
	lab := Lab{Root: cwd}

	if reset {
		die(os.RemoveAll(filepath.Join(lab.Root, ".agent-state")))
		die(os.RemoveAll(filepath.Join(lab.Root, "out")))
	}
	die(os.MkdirAll(filepath.Join(lab.Root, ".agent-state"), 0755))
	die(os.MkdirAll(filepath.Join(lab.Root, "out"), 0755))

	ctx := context.Background()
	for _, mode := range modes {
		fmt.Printf("\n=== %s ===\n", mode)
		switch mode {
		case "ota":
			die(demoObserveThinkAct(ctx, lab))
		case "ralph":
			die(demoRalphLoop(ctx, lab))
		case "react":
			die(demoReAct(ctx, lab))
		case "plan":
			die(demoPlanExecute(ctx, lab))
		case "fs":
			die(demoFileSystemContext(ctx, lab))
		case "checkpoint":
			die(demoCheckpointResume(ctx, lab, false))
		case "resume":
			die(demoCheckpointResume(ctx, lab, true))
		case "paper":
			die(demoPaperToCode(ctx, lab, approve))
		case "all":
			die(demoObserveThinkAct(ctx, lab))
			die(demoRalphLoop(ctx, lab))
			die(demoReAct(ctx, lab))
			die(demoPlanExecute(ctx, lab))
			die(demoFileSystemContext(ctx, lab))
			die(demoCheckpointResume(ctx, lab, false))
			die(demoCheckpointResume(ctx, lab, true))
			die(demoPaperToCode(ctx, lab, true))
		default:
			usage()
			os.Exit(2)
		}
	}
}

func usage() {
	fmt.Println(`Usage:
  go run . --reset all
  go run . ota
  go run . ralph
  go run . react
  go run . plan
  go run . fs
  go run . checkpoint
  go run . resume
  go run . --approve paper

Demos:
  ota         Observe-Think-Act loop
  ralph       Fresh-context checkpoint loop
  react       Thought, action, observation trace
  plan        Plan first, then execute
  fs          File system as durable context
  checkpoint  Save progress and stop
  resume      Resume from the saved checkpoint
  paper       Paper-to-code agent with a human approval gate`)
}

func demoObserveThinkAct(ctx context.Context, lab Lab) error {
	obs, err := observeWorkspace(lab)
	if err != nil {
		return err
	}
	action := "write out/ota-plan.md"
	if fileExists(filepath.Join(lab.Root, "out", "ota-plan.md")) {
		action = "finish because out/ota-plan.md already exists"
	}

	fmt.Println("Observe:")
	for _, item := range obs {
		fmt.Printf("  - %s\n", item)
	}
	fmt.Printf("Think:\n  The smallest useful next action is: %s\n", action)
	if strings.HasPrefix(action, "write ") {
		content := "# OTA Plan\n\n- Read the paper.\n- Extract the API claim.\n- Ask for approval before code generation.\n"
		if err := writeRelative(lab, "out/ota-plan.md", content); err != nil {
			return err
		}
		fmt.Println("Act:\n  Wrote out/ota-plan.md")
		return ctx.Err()
	}
	fmt.Println("Act:\n  No file write needed.")
	return ctx.Err()
}

func demoRalphLoop(ctx context.Context, lab Lab) error {
	statePath := filepath.Join(lab.Root, ".agent-state", "ralph.json")
	cp, err := loadOrNewCheckpoint(statePath, "Fresh worker turns a paper into a reviewed code plan")
	if err != nil {
		return err
	}
	if len(cp.Plan) == 0 {
		cp.Plan = []PlanStep{
			{ID: "1", Title: "Read durable input", Status: "todo"},
			{ID: "2", Title: "Write durable plan", Status: "todo"},
			{ID: "3", Title: "Leave handoff note", Status: "todo"},
		}
	}
	if cp.Done {
		fmt.Println("Checkpoint says the run is already complete.")
		return nil
	}

	step := &cp.Plan[cp.CurrentStep]
	fmt.Printf("Fresh context loaded checkpoint %s at step %s: %s\n", cp.RunID, step.ID, step.Title)
	switch step.ID {
	case "1":
		text, err := readRelative(lab, "sample-paper.md")
		if err != nil {
			return err
		}
		cp.Observations = append(cp.Observations, obs("read", fmt.Sprintf("sample-paper.md has %d bytes", len(text))))
	case "2":
		if err := writeRelative(lab, "out/ralph-plan.md", "# Ralph Plan\n\nA fresh worker should do one bounded step, persist state, and exit.\n"); err != nil {
			return err
		}
		cp.Observations = append(cp.Observations, obs("write", "wrote out/ralph-plan.md"))
	case "3":
		if err := writeRelative(lab, "out/ralph-handoff.md", "# Handoff\n\nNext worker can inspect .agent-state/ralph.json and continue from the recorded step.\n"); err != nil {
			return err
		}
		cp.Observations = append(cp.Observations, obs("handoff", "wrote out/ralph-handoff.md"))
	}
	step.Status = "done"
	cp.CurrentStep++
	if cp.CurrentStep >= len(cp.Plan) {
		cp.Done = true
	}
	cp.UpdatedAt = time.Now().Format(time.RFC3339)
	if err := saveJSON(statePath, cp); err != nil {
		return err
	}
	fmt.Printf("Persisted checkpoint. done=%v current_step=%d\n", cp.Done, cp.CurrentStep)
	return ctx.Err()
}

func demoReAct(ctx context.Context, lab Lab) error {
	traces := []Trace{
		{
			Thought:     "I need evidence before I generate code.",
			Action:      "read_file(sample-paper.md)",
			Observation: "The paper asks for POST /convert and an approval gate.",
		},
		{
			Thought:     "The next useful artifact is a contract, not source code.",
			Action:      "write_file(out/react-contract.md)",
			Observation: "The contract now names route, input, output, and risks.",
		},
		{
			Thought:     "The evidence is enough for a concise answer.",
			Action:      "final",
			Observation: "Return the plan and stop.",
		},
	}
	for i, t := range traces {
		fmt.Printf("Step %d\n", i+1)
		fmt.Printf("  Thought: %s\n", t.Thought)
		fmt.Printf("  Action: %s\n", t.Action)
		fmt.Printf("  Observation: %s\n", t.Observation)
	}
	return writeRelative(lab, "out/react-contract.md", "# ReAct Contract\n\n- Route: POST /convert\n- Input: plain text design note\n- Output: title, components, risks\n- Stop rule: answer after the contract is written\n")
}

func demoPlanExecute(ctx context.Context, lab Lab) error {
	plan := []PlanStep{
		{ID: "P1", Title: "Extract product promise", Status: "todo"},
		{ID: "P2", Title: "Extract API route", Status: "todo"},
		{ID: "P3", Title: "Write prototype README", Status: "todo"},
	}
	fmt.Println("Plan:")
	for _, step := range plan {
		fmt.Printf("  %s %s\n", step.ID, step.Title)
	}
	for i := range plan {
		plan[i].Status = "done"
		fmt.Printf("Execute: %s done\n", plan[i].ID)
	}
	readme := "# Plan-Execute Prototype\n\nThis prototype separated planning from execution. The executor did not invent new steps while running.\n"
	if err := writeRelative(lab, "out/plan-execute-readme.md", readme); err != nil {
		return err
	}
	return ctx.Err()
}

func demoFileSystemContext(ctx context.Context, lab Lab) error {
	files := map[string]string{
		".agent-state/facts.json": `{
  "route": "POST /convert",
  "input": "plain text design note",
  "output": ["title", "components", "risks"]
}
`,
		".agent-state/decision-log.md": "# Decision Log\n\n- Keep source generation behind approval.\n- Store plans before code so reviewers can inspect intent.\n",
		".agent-state/todo.md":         "# Todo\n\n- [x] Extract contract\n- [ ] Generate code\n- [ ] Compile generated service\n",
	}
	var names []string
	for name := range files {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		if err := writeRelative(lab, name, files[name]); err != nil {
			return err
		}
		fmt.Printf("Wrote %s\n", name)
	}
	pack, err := buildContextPack(lab, names)
	if err != nil {
		return err
	}
	fmt.Println("Context pack assembled from durable files:")
	fmt.Println(indent(pack, "  "))
	return ctx.Err()
}

func demoCheckpointResume(ctx context.Context, lab Lab, resume bool) error {
	statePath := filepath.Join(lab.Root, ".agent-state", "checkpoint.json")
	if !resume {
		cp := Checkpoint{
			RunID:       "checkpoint-demo",
			Goal:        "Show that a long agent can stop and continue later",
			CurrentStep: 0,
			Plan: []PlanStep{
				{ID: "1", Title: "Collect evidence", Status: "todo"},
				{ID: "2", Title: "Write summary", Status: "todo"},
			},
			UpdatedAt: time.Now().Format(time.RFC3339),
		}
		cp.Plan[0].Status = "done"
		cp.CurrentStep = 1
		cp.Observations = append(cp.Observations, obs("collect", "evidence collected, stopping before summary"))
		if err := saveJSON(statePath, cp); err != nil {
			return err
		}
		fmt.Println("Saved checkpoint after step 1. Run `go run . resume` to continue.")
		return ctx.Err()
	}

	var cp Checkpoint
	if err := readJSON(statePath, &cp); err != nil {
		return err
	}
	if cp.Done {
		fmt.Println("Checkpoint is already complete.")
		return nil
	}
	if cp.CurrentStep >= len(cp.Plan) {
		return errors.New("checkpoint current_step is outside the plan")
	}
	step := &cp.Plan[cp.CurrentStep]
	step.Status = "done"
	cp.Observations = append(cp.Observations, obs("resume", "wrote summary after reload"))
	cp.Done = true
	cp.UpdatedAt = time.Now().Format(time.RFC3339)
	if err := writeRelative(lab, "out/resume-summary.md", "# Resume Summary\n\nThe agent continued from .agent-state/checkpoint.json instead of relying on chat history.\n"); err != nil {
		return err
	}
	if err := saveJSON(statePath, cp); err != nil {
		return err
	}
	fmt.Println("Resumed from checkpoint and wrote out/resume-summary.md")
	return ctx.Err()
}

func demoPaperToCode(ctx context.Context, lab Lab, approve bool) error {
	paper, err := readRelative(lab, "sample-paper.md")
	if err != nil {
		return err
	}
	route := "POST /convert"
	if !strings.Contains(paper, route) {
		return errors.New("paper did not contain expected route")
	}
	plan := "# Paper To Code Plan\n\n" +
		"1. Read sample-paper.md.\n" +
		"2. Extract the route POST /convert.\n" +
		"3. Generate a tiny Go HTTP service.\n" +
		"4. State unsolved risks in the README.\n"
	if err := writeRelative(lab, "out/paper-to-code-plan.md", plan); err != nil {
		return err
	}
	if !approve {
		cp := Checkpoint{
			RunID:       "paper-to-code",
			Goal:        "Generate code from sample-paper.md",
			WaitingOn:   "human approval to write generated source files",
			CurrentStep: 1,
			Plan: []PlanStep{
				{ID: "1", Title: "Write plan", Status: "done"},
				{ID: "2", Title: "Generate code", Status: "blocked"},
			},
			Observations: []Observation{obs("approval", "plan written; source generation blocked until --approve")},
			UpdatedAt:    time.Now().Format(time.RFC3339),
		}
		if err := saveJSON(filepath.Join(lab.Root, ".agent-state", "paper-to-code-approval.json"), cp); err != nil {
			return err
		}
		fmt.Println("Approval required. Review out/paper-to-code-plan.md, then run `go run . --approve paper`.")
		return ctx.Err()
	}

	if err := writeRelative(lab, "out/sketchflow_service.go", generatedService()); err != nil {
		return err
	}
	if err := writeRelative(lab, "out/README.md", "# SketchFlow Generated Prototype\n\nThis is a tiny generated service skeleton.\n\nWhat it does not solve:\n\n- Authentication\n- Input size limits\n- Production logging\n- Real component extraction beyond simple keyword matching\n"); err != nil {
		return err
	}
	fmt.Println("Approved. Wrote out/sketchflow_service.go and out/README.md")
	return ctx.Err()
}

func observeWorkspace(lab Lab) ([]string, error) {
	entries, err := os.ReadDir(lab.Root)
	if err != nil {
		return nil, err
	}
	var names []string
	for _, entry := range entries {
		names = append(names, entry.Name())
	}
	sort.Strings(names)
	var obs []string
	obs = append(obs, fmt.Sprintf("workspace has %d top-level entries", len(names)))
	if fileExists(filepath.Join(lab.Root, "sample-paper.md")) {
		obs = append(obs, "sample-paper.md is available")
	}
	if fileExists(filepath.Join(lab.Root, "out", "ota-plan.md")) {
		obs = append(obs, "out/ota-plan.md already exists")
	} else {
		obs = append(obs, "out/ota-plan.md is missing")
	}
	return obs, nil
}

func buildContextPack(lab Lab, names []string) (string, error) {
	var b strings.Builder
	for _, name := range names {
		text, err := readRelative(lab, name)
		if err != nil {
			return "", err
		}
		fmt.Fprintf(&b, "\n--- %s ---\n%s", name, text)
	}
	return strings.TrimSpace(b.String()), nil
}

func loadOrNewCheckpoint(path, goal string) (Checkpoint, error) {
	var cp Checkpoint
	if fileExists(path) {
		if err := readJSON(path, &cp); err != nil {
			return cp, err
		}
		return cp, nil
	}
	return Checkpoint{
		RunID:     "run-" + time.Now().Format("20060102-150405"),
		Goal:      goal,
		UpdatedAt: time.Now().Format(time.RFC3339),
	}, nil
}

func generatedService() string {
	return `package main

import (
	"encoding/json"
	"io"
	"net/http"
	"strings"
)

type ConvertResponse struct {
	Title      string   ` + "`json:\"title\"`" + `
	Components []string ` + "`json:\"components\"`" + `
	Risks      []string ` + "`json:\"risks\"`" + `
}

func main() {
	http.HandleFunc("/convert", convert)
	http.ListenAndServe(":8080", nil)
}

func convert(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	body, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	text := strings.ToLower(string(body))
	resp := ConvertResponse{
		Title:      "generated design sketch",
		Components: detectComponents(text),
		Risks: []string{
			"no authentication",
			"no request size limit",
			"keyword extraction only",
		},
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(resp)
}

func detectComponents(text string) []string {
	candidates := []string{"api", "queue", "database", "cache", "worker"}
	var out []string
	for _, c := range candidates {
		if strings.Contains(text, c) {
			out = append(out, c)
		}
	}
	if len(out) == 0 {
		return []string{"service"}
	}
	return out
}
`
}

func obs(step, text string) Observation {
	return Observation{Step: step, Text: text, At: time.Now().Format(time.RFC3339)}
}

func readRelative(lab Lab, name string) (string, error) {
	path, err := safePath(lab, name)
	if err != nil {
		return "", err
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	return string(b), nil
}

func writeRelative(lab Lab, name, content string) error {
	path, err := safePath(lab, name)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		return err
	}
	return os.WriteFile(path, []byte(content), 0644)
}

func safePath(lab Lab, name string) (string, error) {
	if filepath.IsAbs(name) {
		return "", fmt.Errorf("absolute paths are not allowed: %s", name)
	}
	clean := filepath.Clean(name)
	if clean == "." || strings.HasPrefix(clean, ".."+string(os.PathSeparator)) || clean == ".." {
		return "", fmt.Errorf("path escapes lab root: %s", name)
	}
	path := filepath.Join(lab.Root, clean)
	rel, err := filepath.Rel(lab.Root, path)
	if err != nil {
		return "", err
	}
	if strings.HasPrefix(rel, ".."+string(os.PathSeparator)) || rel == ".." {
		return "", fmt.Errorf("path escapes lab root: %s", name)
	}
	return path, nil
}

func saveJSON(path string, v any) error {
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		return err
	}
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	b = append(b, '\n')
	return os.WriteFile(path, b, 0644)
}

func readJSON(path string, v any) error {
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return json.Unmarshal(b, v)
}

func indent(s, prefix string) string {
	lines := strings.Split(s, "\n")
	for i := range lines {
		lines[i] = prefix + lines[i]
	}
	return strings.Join(lines, "\n")
}

func fileExists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

func die(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}
