"""Pytest coverage for the public mini-suite, masking edge cases, and MCP validation fixes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = str(_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import lite_engine  # type: ignore[import-not-found]  # noqa: E402
import mcp_server  # type: ignore[import-not-found]  # noqa: E402
import run_mini_suite  # type: ignore[import-not-found]  # noqa: E402
from lt_check import apply_json_patches, check_text_lt  # type: ignore[import-not-found]  # noqa: E402


def test_public_mini_suite_passes() -> None:
    report = run_mini_suite.run_suite()
    assert report["fault_total"] >= 20
    assert report["missed_faults"] == []
    assert report["fp_cases"] == []
    assert report["markdown_failures"] == []
    assert report["patch_failures"] == []
    assert {"accord", "elision", "homophones", "fuites", "typographie"}.issubset(report["by_family"])


@pytest.mark.parametrize(
    ("family", "text", "expected_rule"),
    [
        ("accord", "Il a manger la pomme.", "FR_E_ER_CONFUSION"),
        ("elision", "Il regarde le arbre dans la cour.", "FR_ELISION_RULE"),
        ("homophones", "Il est accusé à tord par son voisin.", "FR_HOMOPHONE_SYNTAX"),
        ("fuites", "Le dossier est prêt 你好 maintenant.", "FR_CJK_LEAK"),
        ("typographie", 'Il a dit "bonjour" à tous.', "FR_TYPOGRAPHY_QUOTES"),
    ],
)
def test_rule_families(family: str, text: str, expected_rule: str) -> None:
    res = check_text_lt(text, mode="prose", engine="lite")
    rules = {m["rule"] for m in res["matches"]}
    assert expected_rule in rules, f"{family}: expected {expected_rule}, got {rules}"


def test_masking_unclosed_fence_and_mixed_tail() -> None:
    unclosed = "Intro.\n```python\nfoo = 1\nIl a manger la pomme.\n"
    masked = lite_engine.mask_code_and_urls(unclosed)
    assert "Il a manger la pomme." in masked

    mixed = "Avant.\n```python\nfoo = 1\n~~~ \nIl a manger la pomme.\n"
    masked_mixed = lite_engine.mask_code_and_urls(mixed)
    assert "Il a manger la pomme." in masked_mixed

    closed = "Avant.\n```python\nfoo = 1\n```\nAprès."
    masked_closed = lite_engine.mask_code_and_urls(closed)
    assert "foo = 1" not in masked_closed
    assert "Avant." in masked_closed and "Après." in masked_closed


def test_apply_patches_ambiguous_and_unique() -> None:
    text = "Le chat dort. Le chat rêve. Il a manger."
    res = apply_json_patches(
        text,
        [
            {"find": "Le chat", "replace": "La chatte"},
            {"find": "a manger", "replace": "a mangé"},
        ],
    )
    assert res == {
        "text": "Le chat dort. Le chat rêve. Il a mangé.",
        "applied_count": 1,
        "unmatched_count": 0,
        "ambiguous_count": 1,
        "ambiguous_indexes": [0],
    }


def test_mcp_mode_and_engine_must_be_strings() -> None:
    for bad_arg in ({"mode": 123}, {"engine": ["lite"]}, {"mode": None}, {"engine": True}):
        resp = mcp_server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "check_fr", "arguments": {"text": "Bonjour.", **bad_arg}},
            }
        )
        assert resp is not None
        assert resp["result"]["isError"] is True
        err = json.loads(resp["result"]["content"][0]["text"])["error"]
        assert "must be a string" in err


def test_mcp_id_null_is_not_notification() -> None:
    assert mcp_server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    resp = mcp_server.handle_request({"jsonrpc": "2.0", "id": None, "method": "ping"})
    assert resp == {"jsonrpc": "2.0", "id": None, "result": {}}
