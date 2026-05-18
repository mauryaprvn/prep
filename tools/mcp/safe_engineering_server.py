#!/usr/bin/env python3
"""A small read-only MCP server for local engineering questions.

The server intentionally avoids third-party dependencies so it can run in this
prep repo without installing an SDK. It implements the MCP JSON-RPC methods
needed by a stdio client:

- initialize
- tools/list, tools/call
- resources/list, resources/read
- prompts/list, prompts/get

Transport: one JSON-RPC message per line on stdin/stdout.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Optional, Tuple


SERVER_NAME = "safe-engineering-mcp"
SERVER_VERSION = "0.1.0"
LATEST_PROTOCOL_VERSION = "2025-11-25"
SUPPORTED_PROTOCOLS = {"2025-11-25", "2025-06-18", "2024-11-05"}

MAX_OUTPUT_CHARS = 24_000
MAX_FILE_BYTES = 512_000
DEFAULT_MAX_RESULTS = 30
ABSOLUTE_MAX_RESULTS = 80
DEFAULT_EXCERPT_LINES = 120
ABSOLUTE_MAX_EXCERPT_LINES = 240

SKIP_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "node_modules",
    "pdf",
    "venv",
    ".venv",
}


class MCPError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ServerState:
    def __init__(self, root: Path, role: str) -> None:
        self.root = root.resolve()
        self.role = role
        self.allowed_tools = {"repo.search", "repo.read_file_excerpt", "git.read"}


def clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise MCPError(-32602, f"expected integer, got {value!r}")
    return max(minimum, min(parsed, maximum))


def text_arg(args: Dict[str, Any], name: str, default: str = "") -> str:
    value = args.get(name, default)
    if not isinstance(value, str):
        raise MCPError(-32602, f"{name} must be a string")
    return value


def bool_arg(args: Dict[str, Any], name: str, default: bool = False) -> bool:
    value = args.get(name, default)
    if not isinstance(value, bool):
        raise MCPError(-32602, f"{name} must be a boolean")
    return value


def truncate(value: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + f"\n\n[truncated at {limit} characters]"


def resolve_under_root(state: ServerState, user_path: str) -> Path:
    if user_path in {"", "."}:
        candidate = state.root
    else:
        raw = Path(user_path).expanduser()
        candidate = raw if raw.is_absolute() else state.root / raw

    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise MCPError(-32602, f"cannot resolve path {user_path!r}: {exc}") from exc

    if resolved != state.root and state.root not in resolved.parents:
        raise MCPError(-32602, f"path escapes configured root: {user_path!r}")
    return resolved


def rel_path(state: ServerState, path: Path) -> str:
    try:
        return path.relative_to(state.root).as_posix()
    except ValueError:
        return str(path)


def is_probably_binary(sample: bytes) -> bool:
    if b"\x00" in sample:
        return True
    if not sample:
        return False
    control = sum(1 for byte in sample if byte < 32 and byte not in {9, 10, 13})
    return control / len(sample) > 0.20


def read_text_file(path: Path) -> str:
    if not path.is_file():
        raise MCPError(-32602, f"not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise MCPError(-32602, f"file is too large for safe excerpt: {size} bytes")
    data = path.read_bytes()
    if is_probably_binary(data[:4096]):
        raise MCPError(-32602, "refusing to read binary-looking file")
    return data.decode("utf-8", errors="replace")


def iter_candidate_files(start: Path) -> Iterable[Path]:
    if start.is_file():
        yield start
        return
    if not start.is_dir():
        raise MCPError(-32602, f"path does not exist: {start}")

    for dirpath, dirnames, filenames in os.walk(start):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        for filename in filenames:
            path = Path(dirpath) / filename
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            yield path


def tool_repo_search(state: ServerState, args: Dict[str, Any]) -> str:
    query = text_arg(args, "query").strip()
    if not query:
        raise MCPError(-32602, "query is required")
    if len(query) > 300:
        raise MCPError(-32602, "query is too long")

    search_path = resolve_under_root(state, text_arg(args, "path", "."))
    case_sensitive = bool_arg(args, "case_sensitive", False)
    max_results = clamp_int(args.get("max_results"), DEFAULT_MAX_RESULTS, 1, ABSOLUTE_MAX_RESULTS)

    needle = query if case_sensitive else query.lower()
    matches: List[str] = []
    files_scanned = 0

    for path in iter_candidate_files(search_path):
        try:
            text = read_text_file(path)
        except MCPError:
            continue
        files_scanned += 1
        for line_no, line in enumerate(text.splitlines(), start=1):
            haystack = line if case_sensitive else line.lower()
            if needle in haystack:
                clipped = line.strip()
                if len(clipped) > 220:
                    clipped = clipped[:217] + "..."
                matches.append(f"{rel_path(state, path)}:{line_no}: {clipped}")
                if len(matches) >= max_results:
                    break
        if len(matches) >= max_results:
            break

    header = (
        f"repo.search query={query!r} path={rel_path(state, search_path)!r} "
        f"files_scanned={files_scanned} matches={len(matches)}"
    )
    if not matches:
        return header + "\nNo matches."
    return header + "\n" + "\n".join(matches)


def tool_repo_read_file_excerpt(state: ServerState, args: Dict[str, Any]) -> str:
    path_value = text_arg(args, "path").strip()
    if not path_value:
        raise MCPError(-32602, "path is required")
    start_line = clamp_int(args.get("start_line"), 1, 1, 1_000_000)
    line_count = clamp_int(
        args.get("line_count"),
        DEFAULT_EXCERPT_LINES,
        1,
        ABSOLUTE_MAX_EXCERPT_LINES,
    )

    path = resolve_under_root(state, path_value)
    text = read_text_file(path)
    lines = text.splitlines()
    start_idx = min(start_line - 1, len(lines))
    end_idx = min(start_idx + line_count, len(lines))
    numbered = [f"{idx + 1:>5} | {lines[idx]}" for idx in range(start_idx, end_idx)]
    header = (
        f"repo.read_file_excerpt path={rel_path(state, path)!r} "
        f"lines={start_idx + 1}-{end_idx} total_lines={len(lines)}"
    )
    return header + "\n" + "\n".join(numbered)


def run_git(state: ServerState, argv: List[str]) -> Tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["git"] + argv,
            cwd=str(state.root),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MCPError(-32603, "git is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise MCPError(-32603, "git command timed out") from exc
    return completed.returncode, completed.stdout, completed.stderr


def safe_git_path_args(state: ServerState, args: Dict[str, Any]) -> List[str]:
    path_value = text_arg(args, "path", "").strip()
    if not path_value:
        return []
    path = resolve_under_root(state, path_value)
    return ["--", rel_path(state, path)]


def tool_git_read(state: ServerState, args: Dict[str, Any]) -> str:
    action = text_arg(args, "action").strip()
    if action not in {"status", "diff", "log"}:
        raise MCPError(-32602, "action must be one of: status, diff, log")

    path_args = safe_git_path_args(state, args)

    if action == "status":
        code, out, err = run_git(state, ["status", "--short", "--branch"] + path_args)
        label = "git status --short --branch"
    elif action == "diff":
        mode = text_arg(args, "mode", "summary")
        if mode not in {"summary", "patch"}:
            raise MCPError(-32602, "mode must be summary or patch")
        diff_args = ["diff", "--no-ext-diff"]
        if mode == "summary":
            diff_args.append("--stat")
        code, out, err = run_git(state, diff_args + path_args)
        label = "git " + " ".join(diff_args)
    else:
        limit = clamp_int(args.get("limit"), 12, 1, 50)
        log_args = ["log", "--oneline", "--decorate", f"--max-count={limit}"]
        code, out, err = run_git(state, log_args + path_args)
        label = "git " + " ".join(log_args)

    body = out.strip() or err.strip() or "(no output)"
    result = f"{label}\nexit_code={code}\n{body}"
    return truncate(result)


def tool_definitions() -> List[Dict[str, Any]]:
    return [
        {
            "name": "repo.search",
            "title": "Search repository text",
            "description": "Literal text search inside the configured repository root. Read-only and bounded.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Literal text to search for."},
                    "path": {
                        "type": "string",
                        "description": "Optional file or directory under the configured root.",
                        "default": ".",
                    },
                    "case_sensitive": {"type": "boolean", "default": False},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": ABSOLUTE_MAX_RESULTS},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
        {
            "name": "repo.read_file_excerpt",
            "title": "Read a bounded file excerpt",
            "description": "Read numbered lines from one text file under the configured root.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path under the configured root."},
                    "start_line": {"type": "integer", "minimum": 1, "default": 1},
                    "line_count": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": ABSOLUTE_MAX_EXCERPT_LINES,
                        "default": DEFAULT_EXCERPT_LINES,
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
        {
            "name": "git.read",
            "title": "Read git status, diff, or log",
            "description": "Run a small allowlist of read-only git commands: status, diff, log.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "diff", "log"]},
                    "path": {"type": "string", "description": "Optional path under the configured root."},
                    "mode": {
                        "type": "string",
                        "enum": ["summary", "patch"],
                        "default": "summary",
                        "description": "Only used for action=diff.",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 50,
                        "default": 12,
                        "description": "Only used for action=log.",
                    },
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        },
    ]


def resource_list(state: ServerState) -> List[Dict[str, str]]:
    return [
        {
            "uri": "repo://root",
            "name": "Configured repository root",
            "description": "The only filesystem boundary this server will read.",
            "mimeType": "text/plain",
        },
        {
            "uri": "repo://policy",
            "name": "Read-only policy",
            "description": "Safety model, RBAC role, and tool allowlist.",
            "mimeType": "text/plain",
        },
        {
            "uri": "repo://instructions",
            "name": "Repository agent instructions",
            "description": "AGENTS.md excerpt from the configured root, when present.",
            "mimeType": "text/markdown",
        },
    ]


def resource_read(state: ServerState, uri: str) -> str:
    if uri == "repo://root":
        return "\n".join(
            [
                f"root={state.root}",
                f"role={state.role}",
                "boundary=all path arguments must resolve inside root",
            ]
        )
    if uri == "repo://policy":
        return "\n".join(
            [
                "Policy: read-only local engineering context.",
                f"RBAC role: {state.role}",
                "Allowed tools: repo.search, repo.read_file_excerpt, git.read.",
                "Denied by design: shell execution, file writes, network calls, kubectl mutation, Jira mutation, Confluence mutation.",
                "Path rule: every user path is resolved and rejected if it escapes the configured root.",
                "Output rule: file sizes, line counts, result counts, and git output are bounded.",
            ]
        )
    if uri == "repo://instructions":
        instructions = state.root / "AGENTS.md"
        if not instructions.exists():
            return "No AGENTS.md found at the configured root."
        return truncate(read_text_file(instructions), 12_000)
    raise MCPError(-32602, f"unknown resource uri: {uri}")


def prompt_list() -> List[Dict[str, Any]]:
    return [
        {
            "name": "engineering-question-triage",
            "title": "Read-only engineering question triage",
            "description": "Plan and answer an engineering question using bounded read-only evidence.",
            "arguments": [
                {
                    "name": "question",
                    "description": "The engineering question to answer.",
                    "required": True,
                },
                {
                    "name": "evidence_budget",
                    "description": "Maximum number of tool calls to spend before drafting.",
                    "required": False,
                },
            ],
        }
    ]


def prompt_get(arguments: Dict[str, Any]) -> Dict[str, Any]:
    question = text_arg(arguments, "question").strip()
    if not question:
        raise MCPError(-32602, "question is required")
    budget = text_arg(arguments, "evidence_budget", "5").strip() or "5"
    text = f"""Answer this engineering question using only read-only evidence from the MCP server:

Question: {question}

Workflow:
1. Read repo://policy and repo://root before trusting any local evidence.
2. Use at most {budget} tool calls across repo.search, repo.read_file_excerpt, and git.read.
3. Prefer narrow searches, exact file excerpts, and git status/diff/log evidence.
4. In the answer, separate conclusion, evidence, and residual risk.
5. Do not ask for mutation tools; this server is intentionally read-only."""
    return {
        "description": "A reusable prompt for bounded engineering investigation.",
        "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
    }


def call_tool(state: ServerState, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name not in state.allowed_tools:
        raise MCPError(-32602, f"tool is not allowed for role {state.role}: {name}")
    if name == "repo.search":
        text = tool_repo_search(state, args)
    elif name == "repo.read_file_excerpt":
        text = tool_repo_read_file_excerpt(state, args)
    elif name == "git.read":
        text = tool_git_read(state, args)
    else:
        raise MCPError(-32601, f"unknown tool: {name}")
    return {"content": [{"type": "text", "text": text}]}


def result_response(request_id: Any, result: Any) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def error_response(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_request(state: ServerState, request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = request.get("method")
    request_id = request.get("id")
    params = request.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        requested = params.get("protocolVersion")
        protocol = requested if requested in SUPPORTED_PROTOCOLS else LATEST_PROTOCOL_VERSION
        return result_response(
            request_id,
            {
                "protocolVersion": protocol,
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": "Read-only server for repository search, file excerpts, and git inspection.",
            },
        )

    if method == "ping":
        return result_response(request_id, {})

    if method == "tools/list":
        return result_response(request_id, {"tools": tool_definitions()})

    if method == "tools/call":
        name = text_arg(params, "name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            raise MCPError(-32602, "arguments must be an object")
        return result_response(request_id, call_tool(state, name, args))

    if method == "resources/list":
        return result_response(request_id, {"resources": resource_list(state)})

    if method == "resources/read":
        uri = text_arg(params, "uri")
        text = resource_read(state, uri)
        return result_response(
            request_id,
            {"contents": [{"uri": uri, "mimeType": "text/plain", "text": text}]},
        )

    if method == "prompts/list":
        return result_response(request_id, {"prompts": prompt_list()})

    if method == "prompts/get":
        name = text_arg(params, "name")
        if name != "engineering-question-triage":
            raise MCPError(-32602, f"unknown prompt: {name}")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            raise MCPError(-32602, "arguments must be an object")
        return result_response(request_id, prompt_get(args))

    raise MCPError(-32601, f"method not found: {method}")


def serve(state: ServerState) -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        request_id: Any = None
        try:
            request = json.loads(line)
            request_id = request.get("id")
            response = handle_request(state, request)
        except json.JSONDecodeError as exc:
            response = error_response(None, -32700, f"parse error: {exc}")
        except MCPError as exc:
            response = error_response(request_id, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - last-resort JSON-RPC error boundary.
            response = error_response(request_id, -32603, f"internal error: {exc}")

        if response is not None:
            sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
            sys.stdout.flush()


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        default=".",
        help="Repository root the server is allowed to read. Defaults to cwd.",
    )
    parser.add_argument(
        "--role",
        default="reader",
        choices=["reader"],
        help="RBAC role. Only the read-only reader role is implemented.",
    )
    return parser.parse_args(argv)


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    root = Path(args.root)
    if not root.exists() or not root.is_dir():
        sys.stderr.write(f"root must be an existing directory: {root}\n")
        return 2
    serve(ServerState(root, args.role))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
