#!/usr/bin/env python3
"""Minimal pure-stdlib Python stdio MCP server wrapping `lt_check.py --engine lite`.

Keeps the embedded French lexicon warm in memory so each `check_fr` call runs in ~10 ms
instead of paying the ~1 s cold CLI load on every invocation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lite_engine import LITE_ENGINE_VERSION, get_default_session  # type: ignore[import-not-found]  # noqa: E402
from lt_check import (  # type: ignore[import-not-found]  # noqa: E402
    VALID_ENGINES,
    VALID_MODES,
    apply_json_patches,
    check_text_lt,
)

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "OuiouiChocolatineMCP", "version": LITE_ENGINE_VERSION}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "check_fr",
        "description": (
            "Vérifie un texte français (fr-FR) avec le moteur déterministe lite (zéro Java/réseau) "
            "ou lt-http (opt-in). Retourne word_count, error_count, errors_per_1k_words et matches."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Texte français à vérifier."},
                "source_text": {
                    "type": "string",
                    "description": (
                        "Texte source optionnel (noms propres, sigles, termes techniques à ne pas signaler)."
                    ),
                },
                "mode": {
                    "type": "string",
                    "enum": list(VALID_MODES),
                    "default": "prose",
                    "description": "prose (défaut, tolère les virgules stylistiques) ou strict.",
                },
                "engine": {
                    "type": "string",
                    "enum": list(VALID_ENGINES),
                    "default": "lite",
                    "description": "lite (défaut local) ou lt-http (serveur LanguageTool HTTP).",
                },
                "remote_url": {
                    "type": "string",
                    "description": "URL du serveur LanguageTool si engine='lt-http'.",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "apply_patches",
        "description": (
            "Applique une liste ordonnée de micro-patchs chirurgicaux [{\"find\", \"replace\"}] "
            "(une occurrence chacun). Retourne text, applied_count et unmatched_count."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Texte d'origine."},
                "patches": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "find": {"type": "string"},
                            "replace": {"type": "string"},
                        },
                        "required": ["find", "replace"],
                    },
                    "description": "Liste de remplacements uniques.",
                },
            },
            "required": ["text", "patches"],
        },
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "check_fr":
        text = args.get("text")
        if not isinstance(text, str):
            raise ValueError("'text' must be a string")
        source_text = args.get("source_text")
        if source_text is not None and not isinstance(source_text, str):
            raise ValueError("'source_text' must be a string")
        mode = str(args.get("mode", "prose"))
        engine = str(args.get("engine", "lite"))
        remote_url = args.get("remote_url")
        if remote_url is not None and not isinstance(remote_url, str):
            raise ValueError("'remote_url' must be a string")
        return check_text_lt(
            text,
            source_text=source_text,
            mode=mode,
            engine=engine,
            remote_url=remote_url,
        )

    if name == "apply_patches":
        text = args.get("text")
        patches = args.get("patches")
        if not isinstance(text, str):
            raise ValueError("'text' must be a string")
        if not isinstance(patches, list):
            raise ValueError("'patches' must be an array")
        cleaned: list[dict[str, str]] = []
        for idx, item in enumerate(patches):
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("find"), str)
                or not isinstance(item.get("replace"), str)
            ):
                raise ValueError(f"invalid patch at index {idx}")
            cleaned.append({"find": item["find"], "replace": item["replace"]})
        return apply_json_patches(text, cleaned)

    raise KeyError(f"Unknown tool: {name}")


def handle_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message; return None for notifications."""
    msg_id = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}

    if msg_id is None:
        return None

    if method == "initialize":
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_ver if isinstance(client_ver, str) else MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params: missing tool 'name'"},
            }
        tool_name = params["name"]
        tool_args = params.get("arguments") or {}
        if not isinstance(tool_args, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params: 'arguments' must be an object"},
            }
        try:
            payload = _call_tool(tool_name, tool_args)
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                },
            }
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "isError": False,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    """Serve newline-delimited JSON-RPC 2.0 MCP messages over stdio."""
    # Preload the lexicon once so the first tool call stays fast (~10 ms).
    get_default_session()
    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            stdout.flush()
            continue
        if not isinstance(msg, dict):
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
            stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            stdout.flush()
            continue
        resp = handle_request(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    return serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
