CLUSTER ?= orders
CONTEXT ?= kind-$(CLUSTER)
IMAGE   ?= orders:dev
HELM    ?= helm

.PHONY: check test chart kind-up image deploy db-down db-up

# check is what an agent must pass before it says a task is done.
check: test chart

test:
	go vet ./...
	go test -race ./...
	@if command -v staticcheck >/dev/null; then staticcheck ./...; else echo "staticcheck not installed, skipping"; fi

chart:
	@command -v kubeconform >/dev/null || { echo "kubeconform missing: brew install kubeconform"; exit 1; }
	$(HELM) lint charts/orders
	$(HELM) template orders charts/orders | kubeconform -strict -summary

kind-up:
	kind create cluster --name $(CLUSTER)

image:
	docker build -t $(IMAGE) .
	kind load docker-image $(IMAGE) --name $(CLUSTER)

deploy:
	$(HELM) upgrade --install orders charts/orders --kube-context $(CONTEXT) --wait

db-down:
	kubectl --context $(CONTEXT) scale deploy/orders-db --replicas=0

db-up:
	kubectl --context $(CONTEXT) scale deploy/orders-db --replicas=1
