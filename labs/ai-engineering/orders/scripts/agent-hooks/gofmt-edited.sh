#!/bin/bash
# Run gofmt on Go files the agent just edited.
# Claude Code sends tool_input.file_path; Codex sends apply_patch text in tool_input.command.
in=$(cat)
{
  jq -r '.tool_input.file_path // empty' <<<"$in"
  jq -r '.tool_input.command // empty' <<<"$in" | sed -nE 's/^\*\*\* (Update|Add) File: (.*)$/\2/p'
} | while read -r f; do
  if [[ "$f" == *.go && -f "$f" ]]; then gofmt -w "$f"; fi
done
exit 0
