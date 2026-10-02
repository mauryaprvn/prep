.PHONY: check build input eval

# Offline: every test replays recorded responses from a local httptest server.
check:
	go vet ./...
	go test -race ./...
	@if command -v staticcheck >/dev/null; then staticcheck ./...; else echo "staticcheck not installed, skipping"; fi

build:
	go build -o bin/ktriage ./cmd/ktriage

# Show what the model would see for the sample events. No API call.
input:
	go run ./cmd/ktriage -print-input < testdata/events-shop.json

# Offline eval gate: grade the recorded replies; fail if any case fails.
# Change REPLAY to your own recorded label after a live run.
REPLAY ?= example-good
eval:
	go run ./cmd/ktriage-eval -replay $(REPLAY) -min-pass 5
