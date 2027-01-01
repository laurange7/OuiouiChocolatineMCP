#!/usr/bin/env python3
"""Minimal pure-stdlib Python stdio MCP server wrapping `lt_check.py --engine lite`.

Keeps the embedded French lexicon warm in memory so each `check_fr` call runs in ~10 ms
instead of paying the ~1 s cold CLI load on every invocation.
"""

from __future__ import annotations

import json
import sys
import threading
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

_WARM_LOCK = threading.Lock()


def _warm() -> None:
    with _WARM_LOCK:
        get_default_session()


TOOLS: list[dict[str, Any]] = [
    {
        "name": "check_fr",
        "annotations": {"readOnlyHint": True},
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
            "(find doit être unique : s'il apparaît plusieurs fois le patch n'est pas appliqué). "
            "Retourne text, applied_count, unmatched_count, ambiguous_count et ambiguous_indexes."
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


# Derived from ../SKILL.md, adapted to MCP tools with internal references removed.
_WORKFLOW_PROMPT_NAME = "french-prose-workflow"
_WORKFLOW_PROMPT_DESCRIPTION = (
    "Guide de rédaction et relecture française (fr-FR) via la boucle check_fr → micro-patchs → apply_patches."
)
_WORKFLOW_PROMPT_TEXT = (
    "Workflow de rédaction et relecture française (fr-FR) avec les outils MCP check_fr et apply_patches :\n\n"
    "1. **Rédiger par blocs bornés (~400–800 mots)**\n"
    "   - Penser et rédiger directement en français pour préserver syntaxe, prépositions et tournures idiomatiques.\n"
    "   - Utiliser la typographie française standard : guillemets « », tirets cadratins —, cédilles ç, "
    "ligatures œ/æ et majuscules accentuées (É, È, Ê, À, Ç, Œ).\n"
    "   - En récit multi-tours ou RP : rafraîchir un état de scène compact (disposition spatiale, "
    "objets/vêtements, attributs des personnages, registre tu/vous) pour préserver la continuité.\n\n"
    "2. **Vérifier le bloc avec `check_fr`**\n"
    "   - Appeler `check_fr` sur le bloc (`text`). Passer `source_text` lorsque le brief ou le contexte "
    "définit des noms propres, sigles ou termes techniques à ne pas signaler.\n"
    "   - `mode=\"prose\"` (défaut) supprime les alertes stylistiques de virgule et certaines tournures "
    "temporelles soutenues ; `mode=\"strict\"` les active.\n"
    "   - `engine=\"lite\"` (défaut local, rapide) couvre orthographe, accents, cédilles, ligatures, élisions "
    "(dont h aspiré), accords, homophones, subjonctif, cohérence tu/vous, ponctuation et anglicismes/calques.\n"
    "   - `engine=\"lt-http\"` (opt-in avec `remote_url`) peut être utilisé pour une passe grammaticale "
    "profonde sur les accords à longue distance.\n\n"
    "3. **Émettre et appliquer des micro-patchs chirurgicaux avec `apply_patches`**\n"
    "   - Si `error_count == 0`, laisser le bloc intact.\n"
    "   - Si `error_count > 0`, n'examiner que les segments signalés et produire des patchs JSON minimaux "
    "`[{\"find\": \"segment unique de 4 à 10 mots\", \"replace\": \"segment corrigé\"}]` "
    "pour les erreurs réelles (orthographe, jetons corrompus, anglicismes involontaires, accords, conjugaison, "
    "cédille manquante, élision dont h aspiré, ponctuation cassée).\n"
    "   - Ne jamais adopter une suggestion aveuglément si elle ne convient pas au contexte, ne jamais émettre "
    "de patch sans effet (`find == replace`), et laisser les faux positifs stylistiques ou noms propres inventés "
    "intacts (`[]` si toutes les alertes sont des faux positifs).\n"
    "   - Appliquer avec `apply_patches(text, patches)`. Si `ambiguous_indexes` est non vide, élargir `find` "
    "pour rendre l'occurrence unique. Relancer `check_fr` une fois pour confirmer la correction "
    "(annuler tout patch qui augmente `error_count`).\n"
    "   - Documents longs (> 1 000 mots) : découper par paragraphes entiers (~600 mots) et transmettre les "
    "noms propres récurrents dans `source_text`.\n"
    "   - Sessions multi-tours : ajouter le bloc corrigé (et non le brouillon brut) à l'historique.\n\n"
    "4. **Repères de génération et de correction**\n"
    "   - Rédaction : `temperature` entre 0.55 et 0.70, `min_p=0.05`.\n"
    "   - Micro-patchs : `temperature=0.20`, `presence_penalty=0.0`, plafond de raisonnement `1536` jetons."
)

PROMPTS: list[dict[str, Any]] = [
    {
        "name": _WORKFLOW_PROMPT_NAME,
        "description": _WORKFLOW_PROMPT_DESCRIPTION,
    },
]


def _get_prompt(name: str) -> dict[str, Any]:
    if name != _WORKFLOW_PROMPT_NAME:
        raise ValueError(f"Unknown prompt: {name}")
    return {
        "description": _WORKFLOW_PROMPT_DESCRIPTION,
        "messages": [
            {
                "role": "user",
                "content": {"type": "text", "text": _WORKFLOW_PROMPT_TEXT},
            }
        ],
    }


def _call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "check_fr":
        text = args.get("text")
        if not isinstance(text, str):
            raise ValueError("'text' must be a string")
        source_text = args.get("source_text")
        if source_text is not None and not isinstance(source_text, str):
            raise ValueError("'source_text' must be a string")
        mode = args.get("mode", "prose")
        if not isinstance(mode, str):
            raise ValueError("'mode' must be a string")
        engine = args.get("engine", "lite")
        if not isinstance(engine, str):
            raise ValueError("'engine' must be a string")
        remote_url = args.get("remote_url")
        if remote_url is not None and not isinstance(remote_url, str):
            raise ValueError("'remote_url' must be a string")
        if engine == "lite":
            _warm()  # blocks only while the background preload still holds the lock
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
    if "id" not in msg:
        return None

    msg_id = msg["id"]
    method = msg.get("method")
    params = msg.get("params") or {}

    if method == "initialize":
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_ver if isinstance(client_ver, str) else MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "prompts": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": PROMPTS}}

    if method == "prompts/get":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "Invalid params: missing prompt 'name'"},
            }
        try:
            prompt_result = _get_prompt(params["name"])
        except ValueError as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        return {"jsonrpc": "2.0", "id": msg_id, "result": prompt_result}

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
    # Preload in the background so `initialize` answers at once; check_fr waits on the lock.
    threading.Thread(target=_warm, daemon=True).start()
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
