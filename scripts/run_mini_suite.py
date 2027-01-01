#!/usr/bin/env python3
"""Run the public OuiouiChocolatineMCP mini-suite and report recall / false positives."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT_DIR = str(_ROOT / "scripts")
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from lt_check import apply_json_patches, check_text_lt  # type: ignore[import-not-found]  # noqa: E402

DEFAULT_SUITE_PATH = _ROOT / "tests" / "mini_suite.json"


def run_suite(suite_path: Path = DEFAULT_SUITE_PATH) -> dict[str, Any]:
    """Execute all mini-suite cases and return structured recall / FP metrics."""
    data = json.loads(suite_path.read_text(encoding="utf-8"))

    fault_hits = 0
    fault_total = 0
    by_family: dict[str, list[int]] = {}
    missed_faults: list[dict[str, Any]] = []

    for case in data["fault_cases"]:
        expected = set(case.get("expected_rules") or [])
        if not expected:
            continue
        fault_total += 1
        fam = case["family"]
        stats = by_family.setdefault(fam, [0, 0])
        stats[1] += 1
        res = check_text_lt(case["text"], source_text=case.get("source_text"), mode="prose", engine="lite")
        got = {m["rule"] for m in res["matches"]}
        if got & expected:
            fault_hits += 1
            stats[0] += 1
        else:
            missed_faults.append(
                {
                    "id": case["id"],
                    "family": fam,
                    "expected": sorted(expected),
                    "got": sorted(got),
                    "text": case["text"],
                }
            )

    fp_cases: list[dict[str, Any]] = []
    protected_total = len(data["protected_cases"])
    for case in data["protected_cases"]:
        res = check_text_lt(case["text"], source_text=case.get("source_text"), mode="prose", engine="lite")
        if res["error_count"] > 0:
            fp_cases.append(
                {
                    "id": case["id"],
                    "error_count": res["error_count"],
                    "rules": [m["rule"] for m in res["matches"]],
                    "text": case["text"],
                }
            )

    md_failures: list[dict[str, Any]] = []
    for case in data["markdown_cases"]:
        res = check_text_lt(case["text"], mode="prose", engine="lite")
        got = {m["rule"] for m in res["matches"]}
        if case["expect_errors"]:
            expected = set(case.get("expected_rules") or [])
            if res["error_count"] == 0 or (expected and not (got & expected)):
                md_failures.append({"id": case["id"], "expected": sorted(expected), "got": sorted(got)})
        else:
            if res["error_count"] > 0:
                md_failures.append({"id": case["id"], "expected": [], "got": sorted(got)})

    patch_failures: list[dict[str, Any]] = []
    for case in data["patch_cases"]:
        res = apply_json_patches(case["text"], case["patches"])
        expected_res = {
            "text": case["expected_text"],
            "applied_count": case["applied_count"],
            "unmatched_count": case["unmatched_count"],
            "ambiguous_count": case["ambiguous_count"],
            "ambiguous_indexes": case["ambiguous_indexes"],
        }
        if res != expected_res:
            patch_failures.append({"id": case["id"], "expected": expected_res, "got": res})

    return {
        "fault_hits": fault_hits,
        "fault_total": fault_total,
        "recall": (fault_hits / fault_total) if fault_total else 1.0,
        "by_family": {k: {"hits": v[0], "total": v[1]} for k, v in sorted(by_family.items())},
        "missed_faults": missed_faults,
        "protected_total": protected_total,
        "false_positives": len(fp_cases),
        "fp_cases": fp_cases,
        "markdown_total": len(data["markdown_cases"]),
        "markdown_failures": md_failures,
        "patch_total": len(data["patch_cases"]),
        "patch_failures": patch_failures,
    }


def main() -> int:
    report = run_suite()
    print(f"Rappel fautes : {report['fault_hits']}/{report['fault_total']} ({report['recall'] * 100:.1f}%)")
    for fam, s in report["by_family"].items():
        pct = (s["hits"] / s["total"] * 100) if s["total"] else 100.0
        print(f"  - {fam}: {s['hits']}/{s['total']} ({pct:.1f}%)")
    print(f"Faux positifs (protégés) : {report['false_positives']}/{report['protected_total']}")
    print(
        f"Markdown technique : {report['markdown_total'] - len(report['markdown_failures'])}/"
        f"{report['markdown_total']} ok"
    )
    print(
        f"Patchs (dont ambigus) : {report['patch_total'] - len(report['patch_failures'])}/"
        f"{report['patch_total']} ok"
    )

    if report["missed_faults"]:
        print("\nFautes manquées :")
        for item in report["missed_faults"]:
            print(f"  [{item['id']}] expected={item['expected']} got={item['got']} text={item['text']!r}")
    if report["fp_cases"]:
        print("\nFaux positifs :")
        for item in report["fp_cases"]:
            print(f"  [{item['id']}] rules={item['rules']} text={item['text']!r}")
    if report["markdown_failures"]:
        print("\nÉchecs Markdown :")
        for item in report["markdown_failures"]:
            print(f"  [{item['id']}] expected={item['expected']} got={item['got']}")
    if report["patch_failures"]:
        print("\nÉchecs patchs :")
        for item in report["patch_failures"]:
            print(f"  [{item['id']}] expected={item['expected']} got={item['got']}")

    ok = (
        not report["missed_faults"]
        and not report["fp_cases"]
        and not report["markdown_failures"]
        and not report["patch_failures"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
