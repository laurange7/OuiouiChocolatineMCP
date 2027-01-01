"""End-to-end tests for the stdlib Python stdio MCP server (OuiouiChocolatineMCP)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

MCP_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "mcp_server.py"


def _run_session(messages: list[dict]) -> list[dict]:
    payload = "\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n"
    proc = subprocess.run(
        [sys.executable, str(MCP_SCRIPT)],
        input=payload,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=30,
        check=True,
    )
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def test_mcp_stdio_roundtrip() -> None:
    responses = _run_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "check_fr", "arguments": {"text": "Il a manger la pomme."}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "apply_patches",
                    "arguments": {
                        "text": "Il a manger la pomme.",
                        "patches": [{"find": "a manger", "replace": "a mangé"}],
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "check_fr", "arguments": {"text": "Il a mangé la pomme."}},
            },
            {"jsonrpc": "2.0", "id": 6, "method": "unknown/method"},
        ]
    )

    by_id = {r["id"]: r for r in responses}
    assert set(by_id) == {1, 2, 3, 4, 5, 6}

    assert by_id[1]["result"]["serverInfo"]["name"] == "OuiouiChocolatineMCP"
    assert by_id[1]["result"]["capabilities"] == {"tools": {}}
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == ["check_fr", "apply_patches"]

    check_bad = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert by_id[3]["result"]["isError"] is False
    assert check_bad["error_count"] >= 1

    patched = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert patched == {"text": "Il a mangé la pomme.", "applied_count": 1, "unmatched_count": 0}

    check_ok = json.loads(by_id[5]["result"]["content"][0]["text"])
    assert check_ok["error_count"] == 0

    assert by_id[6]["error"]["code"] == -32601


def test_mcp_tool_error_reports_is_error() -> None:
    responses = _run_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "check_fr", "arguments": {}}},
        ]
    )
    assert all(r["result"]["isError"] is True for r in responses)
