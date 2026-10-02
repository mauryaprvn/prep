#!/bin/bash
# Allow kubectl only against kind-* contexts. Exit 2 blocks the tool call.
cmd=$(jq -r '.tool_input.command // empty')
[[ "$cmd" == *kubectl* ]] || exit 0

ctx=$(sed -nE 's/.*--context[= ]([^ ]+).*/\1/p' <<<"$cmd")
[[ -n "$ctx" ]] || ctx=$(kubectl config current-context 2>/dev/null)

if [[ "$ctx" != kind-* ]]; then
  echo "Blocked: kubectl context '$ctx' is not a kind cluster. Use --context kind-orders." >&2
  exit 2
fi
