#!/bin/bash
# Block edits to the files that define "done": the Makefile and the acceptance test.
# Claude Code sends tool_input.file_path; Codex sends apply_patch text in tool_input.command.
in=$(cat)
{
  jq -r '.tool_input.file_path // empty' <<<"$in"
  jq -r '.tool_input.command // empty' <<<"$in" | sed -nE 's/^\*\*\* (Update|Add|Delete) File: (.*)$/\2/p'
} | while read -r f; do
  case "$f" in
    Makefile | */Makefile | *readyz_test.go)
      echo "Blocked: $f defines the check. Fix the code, not the check." >&2
      exit 2
      ;;
  esac
done
