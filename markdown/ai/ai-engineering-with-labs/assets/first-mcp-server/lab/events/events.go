package events

import "fmt"

// Input is the application operation's argument type. MCP exposes its JSON
// shape to clients, but the values still need to be checked before a read.
type Input struct {
	Namespace string `json:"namespace" jsonschema:"Kubernetes namespace"`
	Pod       string `json:"pod" jsonschema:"Pod name"`
}

type Event struct {
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type Output struct {
	Source string  `json:"source"`
	Events []Event `json:"events"`
}

// GetPodEvents reads one saved fixture. A real service would derive the allowed
// scope from its authenticated caller rather than hard-code it here.
func GetPodEvents(in Input) (Output, error) {
	if in.Namespace != "payments" || in.Pod != "checkout-1" {
		return Output{}, fmt.Errorf("no saved events for %s/%s", in.Namespace, in.Pod)
	}
	return Output{
		Source: "saved_pod_events",
		Events: []Event{{Reason: "FailedScheduling", Message: "Insufficient cpu"}},
	}, nil
}
