#!/usr/bin/env python3
"""Run a tiny AI-style flow against the local safe MCP server.

This is deliberately not an LLM wrapper. It shows the engineering loop an agent
would execute: read policy, inspect available tools, gather evidence, then
synthesize a bounded answer with citations to local evidence.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional


DEFAULT_QUESTION = (
    "Can an AI safely use this local MCP server to answer repo questions, "
    "and where should I review the implementation?"
)


class MCPClient:
    def __init__(self, server_path: Path, root: Path) -> None:
        self.next_id = 1
        self.proc = subprocess.Popen(
            [sys.executable, str(server_path), "--root", str(root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def request(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self.proc.stdin is None or self.proc.stdout is None:
            raise RuntimeError("MCP process pipes are closed")
        request_id = self.next_id
        self.next_id += 1
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

        line = self.proc.stdout.readline()
        if not line:
            stderr = self.proc.stderr.read() if self.proc.stderr else ""
            raise RuntimeError(f"MCP server exited unexpectedly. stderr={stderr}")
        response = json.loads(line)
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["result"]

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        return "\n".join(part["text"] for part in result["content"] if part["type"] == "text")

    def read_resource(self, uri: str) -> str:
        result = self.request("resources/read", {"uri": uri})
        return "\n".join(part["text"] for part in result["contents"])


def first_lines(text: str, limit: int) -> List[str]:
    return text.splitlines()[:limit]


def synthesize_answer(
    question: str,
    policy: str,
    tools: List[str],
    status: str,
    search: str,
    excerpt: str,
) -> str:
    search_hits = [line for line in search.splitlines()[1:] if ":" in line]
    excerpt_header = excerpt.splitlines()[0] if excerpt else "no excerpt"

    lines = [
        "# AI Flow Answer",
        "",
        f"Question: {question}",
        "",
        "Conclusion:",
        "- Yes, this is the right kind of MCP server for local repo questions: it exposes only read-only tools, enforces one filesystem root, and bounds outputs.",
        "- Review the server first, then the tutorial note, then run this demo flow when you want to see the tool loop end-to-end.",
        "",
        "Evidence gathered through MCP:",
        f"- Tools advertised by tools/list: {', '.join(tools)}.",
        f"- Policy resource says: {first_lines(policy, 4)[0]}",
        f"- Git status came from git.read: {first_lines(status, 3)}.",
        f"- Search found MCP material: {search_hits[:5] if search_hits else 'no MCP note matches yet'}.",
        f"- File excerpt came from repo.read_file_excerpt: {excerpt_header}.",
        "",
        "Residual risk:",
        "- This demo uses stdio without user authentication because it is local. In a shared or remote deployment, put auth, audit, and per-tool RBAC in front of the same read-only policy.",
    ]
    return "\n".join(lines)


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Repo root to pass to the MCP server.")
    parser.add_argument("--question", default=DEFAULT_QUESTION, help="Question for the flow to answer.")
    return parser.parse_args(argv)


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    server_path = root / "tools" / "mcp" / "safe_engineering_server.py"
    client = MCPClient(server_path, root)
    try:
        client.request(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "clientInfo": {"name": "demo-ai-flow", "version": "0.1.0"},
                "capabilities": {},
            },
        )
        tools_result = client.request("tools/list")
        tools = [tool["name"] for tool in tools_result["tools"]]
        policy = client.read_resource("repo://policy")
        status = client.call_tool("git.read", {"action": "status"})
        search = client.call_tool(
            "repo.search",
            {"query": "MCP", "path": "markdown/ai", "max_results": 10},
        )
        excerpt = client.call_tool(
            "repo.read_file_excerpt",
            {
                "path": "tools/mcp/safe_engineering_server.py",
                "start_line": 1,
                "line_count": 90,
            },
        )
        print(synthesize_answer(args.question, policy, tools, status, search, excerpt))
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
