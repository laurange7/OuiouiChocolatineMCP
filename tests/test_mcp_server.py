"""End-to-end tests for the stdlib Python stdio MCP server (OuiouiChocolatineMCP)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import time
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
    assert by_id[1]["result"]["capabilities"] == {"tools": {}, "prompts": {}}
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == ["check_fr", "apply_patches"]

    check_bad = json.loads(by_id[3]["result"]["content"][0]["text"])
    assert by_id[3]["result"]["isError"] is False
    assert check_bad["error_count"] >= 1

    patched = json.loads(by_id[4]["result"]["content"][0]["text"])
    assert patched == {
        "text": "Il a mangé la pomme.",
        "applied_count": 1,
        "unmatched_count": 0,
        "ambiguous_count": 0,
        "ambiguous_indexes": [],
    }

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


def test_mcp_readonly_hint_and_match_spans() -> None:
    text = "Il a manger la pomme."
    responses = _run_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "check_fr", "arguments": {"text": text}},
            },
        ]
    )
    by_id = {r["id"]: r for r in responses}
    tools = {t["name"]: t for t in by_id[1]["result"]["tools"]}
    assert tools["check_fr"]["annotations"]["readOnlyHint"] is True
    assert "readOnlyHint" not in tools["apply_patches"].get("annotations", {})
    matches = json.loads(by_id[2]["result"]["content"][0]["text"])["matches"]
    assert matches
    for m in matches:
        assert 0 <= m["offset"] and m["length"] > 0 and m["offset"] + m["length"] <= len(text)


def test_mcp_apply_patches_ambiguous() -> None:
    text = "Le chat dort. Le chat rêve."
    responses = _run_session(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "apply_patches",
                    "arguments": {
                        "text": text,
                        "patches": [{"find": "Le chat", "replace": "La chatte"}],
                    },
                },
            }
        ]
    )
    result = json.loads(responses[0]["result"]["content"][0]["text"])
    assert result == {
        "text": text,
        "applied_count": 0,
        "unmatched_count": 0,
        "ambiguous_count": 1,
        "ambiguous_indexes": [0],
    }


def test_mcp_initialize_before_slow_warmup(monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(MCP_SCRIPT.parent))
    import mcp_server

    done = threading.Event()

    def slow() -> None:
        with mcp_server._WARM_LOCK:
            time.sleep(0.5)
            done.set()

    monkeypatch.setattr(mcp_server, "_warm", slow)
    seen: list[bool] = []

    class Out(io.StringIO):
        def write(self, s: str) -> int:
            seen.append(done.is_set())
            return super().write(s)

    line = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n"
    mcp_server.serve_stdio(io.StringIO(line), Out())
    assert seen == [False]


def test_mcp_prompts_stdio_roundtrip() -> None:
    responses = _run_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "prompts/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "french-prose-workflow"}},
            {"jsonrpc": "2.0", "id": 4, "method": "prompts/get", "params": {"name": "unknown-prompt"}},
            {"jsonrpc": "2.0", "id": 5, "method": "prompts/get", "params": {}},
        ]
    )
    by_id = {r["id"]: r for r in responses}
    assert "prompts" in by_id[1]["result"]["capabilities"]

    prompts = by_id[2]["result"]["prompts"]
    assert len(prompts) >= 1
    assert prompts[0]["name"] == "french-prose-workflow"
    assert prompts[0]["description"]

    result = by_id[3]["result"]
    assert result["description"]
    messages = result["messages"]
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    text = messages[0]["content"]["text"]
    assert messages[0]["content"]["type"] == "text"
    assert "check_fr" in text
    assert "apply_patches" in text
    for forbidden in (
        "SKILL.md",
        "lt_check.py",
        "Tickets",
        "Mode B",
        "2026-12-27",
        "LiteSpellSession",
        "polish_text_with_lt",
    ):
        assert forbidden not in text

    assert by_id[4]["error"]["code"] == -32602
    assert by_id[5]["error"]["code"] == -32602
