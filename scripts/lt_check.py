#!/usr/bin/env python3
"""Portable LanguageTool FR HTTP checker and surgical micro-patch loop (Apache-2.0).

Pure Python stdlib client for any local or Docker LanguageTool `/v2/check` endpoint.
"""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
from lite_rules import _ACRONYM_RE  # type: ignore[import-not-found]  # noqa: E402

DEFAULT_LT_URL = "http://localhost:8010"
VALID_MODES = ("prose", "strict")
VALID_ENGINES = ("lt-http", "lite")

# Stylistic comma rules suppressed in `prose` mode to preserve narrative rhythm and author voice.
PROSE_SUPPRESSED_RULES = frozenset(
    {
        "DEBUT_PHRASE_VIRGULE",
        "DEBUT_DE_PHRASE_VIRGULE",
        "VIRGULE_DEBUT_PHRASE",
        "VIRGULE_EN_DEBUT_DE_PHRASE",
        "VIRGULE_APRES_ADVERBE",
        "ET_VIRGULE",
        "MAIS_VIRGULE",
        "CAR_VIRGULE",
        "OR_VIRGULE",
        "DONC_VIRGULE",
        "COMMA_COMPOUND_SENTENCE",
    }
)

_FILTERABLE_RULES = frozenset({"FR_SPELLING_RULE", "XXieme"})
_LIGATURE_ELISION_RE = re.compile(r"^[ldjnmstc]['’][æœ]", flags=re.IGNORECASE)
_WORD_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+(?:['’-][A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+)*")
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")
_MD_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")


def strip_markdown_for_lt(text: str) -> str:
    """Remove Markdown formatting (bold/italic, pipes, headings, links) before LanguageTool FR check."""
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or _MD_TABLE_SEP_RE.match(line) or _MD_HR_RE.match(line):
            continue
        if line.startswith("```"):
            continue
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^>\s?", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"\*\*|__|~~|`", "", line)
        line = re.sub(r"(?<!\w)\*(?!\s)|(?<!\s)\*(?!\w)", "", line)
        if "|" in line:
            cells = [c.strip() for c in line.strip("|").split("|") if c.strip()]
            line = " : ".join(cells) + ("." if cells and not cells[-1].endswith((".", "!", "?", ":")) else "")
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


class LanguageToolError(RuntimeError):
    """Raised when the LanguageTool HTTP server is unreachable or returns an invalid response."""


def _build_check_url(remote_url: str) -> str:
    url = remote_url.rstrip("/")
    return url if url.endswith("/v2/check") else f"{url}/v2/check"


def _extract_match_fields(m: Any) -> tuple[str, int | None, int | None, str, str, list[str]]:
    if isinstance(m, dict):
        rule_obj = m.get("rule")
        if isinstance(rule_obj, dict):
            rule_id = str(rule_obj.get("id", ""))
        else:
            rule_id = str(rule_obj or m.get("ruleId") or m.get("rule_id") or "")
        offset = m.get("offset")
        length = m.get("length")
        if length is None:
            length = m.get("errorLength", m.get("error_length"))
        message = str(m.get("message", ""))
        ctx = m.get("context", "")
        context = str(ctx.get("text", "")) if isinstance(ctx, dict) else str(ctx)
        raw_repls = m.get("replacements") or []
    else:
        rule_id = str(getattr(m, "rule_id", None) or getattr(m, "ruleId", ""))
        offset = getattr(m, "offset", None)
        length = getattr(m, "error_length", None)
        if length is None:
            length = getattr(m, "errorLength", None)
        message = str(getattr(m, "message", ""))
        context = str(getattr(m, "context", ""))
        raw_repls = getattr(m, "replacements", []) or []

    replacements = [
        str(r.get("value", "")) if isinstance(r, dict) else str(r) for r in raw_repls
    ][:3]
    return rule_id, offset, length, message, context, replacements


def _filter_matches(
    matches: list[Any],
    text: str,
    source_text: str | None = None,
    *,
    mode: str = "prose",
) -> list[dict[str, Any]]:
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {VALID_MODES}")
    norm_source = source_text.replace("’", "'").replace("‘", "'") if source_text else ""
    kept: list[dict[str, Any]] = []
    for m in matches:
        rule_id, offset, length, message, context, replacements = _extract_match_fields(m)
        if mode == "prose" and rule_id in PROSE_SUPPRESSED_RULES:
            continue
        if isinstance(offset, int) and isinstance(length, int) and offset >= 0 and length > 0:
            span = text[offset : offset + length]
            if rule_id == "PAS_D_ELISION" and _LIGATURE_ELISION_RE.match(span):
                continue
            if rule_id in _FILTERABLE_RULES and span:
                if _ACRONYM_RE.fullmatch(span) and sum(ch != "-" for ch in span) >= 2:
                    continue
                if norm_source:
                    norm_span = span.replace("’", "'").replace("‘", "'")
                    prefix = r"(?<!\w)" if norm_span[0].isalnum() else ""
                    suffix = r"(?!\w)" if norm_span[-1].isalnum() else ""
                    if re.search(rf"{prefix}{re.escape(norm_span)}{suffix}", norm_source):
                        continue
                    # Also match Title-Case proper nouns written in ALL CAPS in the source (e.g. DELCROS -> Delcros).
                    if (
                        rule_id == "FR_SPELLING_RULE"
                        and norm_span[0].isupper()
                        and re.search(rf"{prefix}{re.escape(norm_span.upper())}{suffix}", norm_source)
                    ):
                        continue
        item = {"rule": rule_id, "message": message, "context": context, "replacements": replacements}
        if isinstance(offset, int) and isinstance(length, int) and offset >= 0 and length > 0:
            item.update(offset=offset, length=length)
        kept.append(item)
    return kept


def check_http_lt(
    text: str,
    *,
    remote_url: str = DEFAULT_LT_URL,
    language: str = "fr",
    timeout: float = 30.0,
) -> list[dict[str, Any]]:
    """Query a LanguageTool `/v2/check` HTTP endpoint using Python stdlib only."""
    url = _build_check_url(remote_url)
    payload = urllib.parse.urlencode({"text": text, "language": language}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raise LanguageToolError(
            f"LanguageTool HTTP error {exc.code} from {url}: {exc.reason}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LanguageToolError(
            f"LanguageTool HTTP server unreachable at {url}: {exc}"
        ) from exc

    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise LanguageToolError(f"Invalid JSON response from LanguageTool at {url}: {exc}") from exc

    matches = data.get("matches", []) if isinstance(data, dict) else None
    if not isinstance(matches, list):
        raise LanguageToolError(f"Unexpected LanguageTool response schema from {url}")
    return matches


def _load_lite_check() -> Callable[..., dict[str, Any]]:
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    from lite_engine import check_text_lite  # type: ignore[import-not-found]

    return check_text_lite


def check_text_lt(
    text: str,
    *,
    source_text: str | None = None,
    remote_url: str | None = None,
    mode: str = "prose",
    engine: str = "lite",
    lt_session: Any | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Run LanguageTool FR over HTTP or local `--engine lite` with false-positive filtering."""
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {VALID_MODES}")
    if engine not in VALID_ENGINES:
        raise ValueError(f"Unsupported engine {engine!r}; expected one of {VALID_ENGINES}")
    if engine == "lite" and lt_session is None:
        return _load_lite_check()(text, source_text=source_text, mode=mode)
    wc = len(_WORD_RE.findall(text))
    if lt_session is not None:
        params = inspect.signature(lt_session.check).parameters
        accepts_mode = "mode" in params or any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        rep = (
            lt_session.check(text, source_text=source_text, mode=mode)
            if accepts_mode
            else lt_session.check(text, source_text=source_text)
        )
        if isinstance(rep, dict):
            if mode == "prose" and rep.get("matches"):
                matches = [m for m in rep["matches"] if str(m.get("rule", "")) not in PROSE_SUPPRESSED_RULES]
                if len(matches) != len(rep["matches"]):
                    wc_rep = rep.get("word_count", wc)
                    err_cnt = len(matches)
                    return {
                        **rep,
                        "word_count": wc_rep,
                        "error_count": err_cnt,
                        "errors_per_1k_words": round(err_cnt * 1000.0 / wc_rep, 2) if wc_rep else 0.0,
                        "matches": matches,
                    }
            return rep
        full_matches = getattr(rep, "matches", None)
        matches = list(full_matches if full_matches is not None else rep.sample_matches)
        if mode == "prose":
            before_len = len(matches)
            matches = [m for m in matches if str(m.get("rule", "")) not in PROSE_SUPPRESSED_RULES]
            if full_matches is not None:
                error_count = len(matches)
            elif rep.error_count is not None and rep.error_count > before_len:
                error_count = max(len(matches), rep.error_count - (before_len - len(matches)))
            else:
                error_count = len(matches)
            per_1k = round(error_count * 1000.0 / wc, 2) if wc else 0.0
        else:
            error_count = rep.error_count
            per_1k = rep.errors_per_1k_words
        return {
            "word_count": wc,
            "error_count": error_count,
            "errors_per_1k_words": per_1k,
            "matches": matches,
        }

    url = remote_url or os.environ.get("LT_URL") or DEFAULT_LT_URL
    clean = strip_markdown_for_lt(text)
    wc = len(_WORD_RE.findall(clean))
    raw_matches = check_http_lt(clean, remote_url=url, timeout=timeout)
    filtered = _filter_matches(raw_matches, clean, source_text=source_text, mode=mode)
    per_1k = round(len(filtered) * 1000.0 / wc, 2) if wc else 0.0
    return {
        "word_count": wc,
        "error_count": len(filtered),
        "errors_per_1k_words": per_1k,
        "matches": filtered,
    }


def parse_json_patches(raw: str) -> tuple[list[dict[str, str]] | None, str | None]:
    """Parse [{"find": "...", "replace": "..."}] from raw LLM output."""
    s = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", s)
    if m:
        s = m.group(1)
    else:
        lo, hi = s.find("["), s.rfind("]")
        if lo != -1 and hi > lo:
            s = s[lo : hi + 1]
    try:
        data = json.loads(s)
    except json.JSONDecodeError as exc:
        return None, f"json_decode_error: {exc}"
    if not isinstance(data, list):
        return None, "expected_json_array"
    cleaned: list[dict[str, str]] = []
    for idx, item in enumerate(data):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("find"), str)
            or not isinstance(item.get("replace"), str)
        ):
            return None, f"invalid_patch_at_{idx}"
        if item["find"] and item["find"] != item["replace"]:
            cleaned.append({"find": item["find"], "replace": item["replace"]})
    return cleaned, None


def apply_json_patches(text: str, patches: list[dict[str, str]]) -> dict[str, Any]:
    """Apply surgical find/replace patches once each in order."""
    out = text
    applied = 0
    unmatched = 0
    ambiguous: list[int] = []
    for i, p in enumerate(patches):
        n = out.count(p["find"]) if p["find"] else 0
        if n == 1:
            out = out.replace(p["find"], p["replace"], 1)
            applied += 1
        elif n == 0:
            unmatched += 1
        else:
            ambiguous.append(i)  # not applied: client must give a unique excerpt
    return {
        "text": out,
        "applied_count": applied,
        "unmatched_count": unmatched,
        "ambiguous_count": len(ambiguous),
        "ambiguous_indexes": ambiguous,
    }


def build_lt_patch_prompt(text: str, matches: list[dict[str, Any]]) -> str:
    """Build a focused French micro-patch prompt from LanguageTool matches (including top suggestions)."""
    lines: list[str] = []
    for i, m in enumerate(matches, 1):
        sugg = m.get("replacements") or []
        sugg_txt = f" | Suggestions : {', '.join(str(s) for s in sugg[:3])}" if sugg else ""
        lines.append(f"{i}. [{m['rule']}] {m['message']}{sugg_txt} — Extrait : {m['context']}")
    issues = "\n".join(lines)
    return (
        "Voici un texte en français et la liste des anomalies signalées par LanguageTool.\n"
        "Corrige uniquement les vraies fautes de français (orthographe, accord, conjugaison, cédille, élision "
        "y compris devant h aspiré, ponctuation, anglicisme involontaire, caractère intrusif ou mot corrompu) "
        "en conservant intact le style et le registre, et en ignorant les éventuels faux positifs (noms propres, "
        "citations volontaires).\n"
        "N'adopte jamais une suggestion si elle ne fait pas sens dans le contexte de la phrase : reconstitue "
        "alors le mot juste depuis le sens de la phrase.\n"
        "Réponds uniquement par un tableau JSON valide de la forme :\n"
        '[{"find": "extrait exact unique de 4 à 10 mots contenant la faute", "replace": "extrait corrigé"}]\n'
        "N'émets jamais de patch identique (find == replace). "
        "Si toutes les alertes sont des faux positifs, réponds [].\n\n"
        f"Anomalies LanguageTool :\n{issues}\n\n"
        f"Texte :\n{text}"
    )


def polish_text_with_lt(
    text: str,
    *,
    fix_call_fn: Callable[[str], tuple[str, int | None]],
    source_text: str | None = None,
    remote_url: str | None = None,
    mode: str = "prose",
    engine: str = "lite",
    lt_session: Any | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Run LanguageTool FR (or lite engine) -> surgical LLM micro-patch -> re-check on a French block."""
    before = check_text_lt(
        text,
        source_text=source_text,
        remote_url=remote_url,
        mode=mode,
        engine=engine,
        lt_session=lt_session,
        timeout=timeout,
    )
    if before["error_count"] == 0:
        return {
            "clean_text": text,
            "lt_before": before,
            "lt_after": before,
            "rolled_back": False,
            "elapsed_s": 0.0,
            "reasoning_tokens": 0,
            "patch_stats": {
                "patch_count": 0,
                "applied_count": 0,
                "unmatched_count": 0,
                "parse_error": None,
                "patches": [],
            },
        }

    prompt = build_lt_patch_prompt(text, before["matches"])
    t0 = time.monotonic()
    raw_reply, rtok = fix_call_fn(prompt)
    elapsed_s = round(time.monotonic() - t0, 2)
    patches, perr = parse_json_patches(raw_reply)
    if perr is None and patches is not None:
        applied = apply_json_patches(text, patches)
        clean_text = applied["text"]
        pstats = {
            "patch_count": len(patches),
            "applied_count": applied["applied_count"],
            "unmatched_count": applied["unmatched_count"],
            "parse_error": None,
            "patches": patches,
        }
    else:
        clean_text = text
        pstats = {"patch_count": 0, "applied_count": 0, "unmatched_count": 0, "parse_error": perr, "patches": []}

    after = check_text_lt(
        clean_text,
        source_text=source_text,
        remote_url=remote_url,
        mode=mode,
        engine=engine,
        lt_session=lt_session,
        timeout=timeout,
    )
    rolled_back = False
    if pstats["applied_count"] > 0 and after["error_count"] > before["error_count"]:
        clean_text = text
        after = before
        rolled_back = True
    return {
        "clean_text": clean_text,
        "lt_before": before,
        "lt_after": after,
        "rolled_back": rolled_back,
        "elapsed_s": elapsed_s,
        "reasoning_tokens": rtok or 0,
        "patch_stats": pstats,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LanguageTool FR checker and surgical patch applier.")
    parser.add_argument("--file", type=Path, help="Input French text file (reads stdin if omitted).")
    parser.add_argument(
        "--source-file", type=Path, default=None, help="Optional brief/context file for proper-noun filtering."
    )
    parser.add_argument(
        "--remote-url",
        default=None,
        help=f"LanguageTool server URL (default: $LT_URL or {DEFAULT_LT_URL}).",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="prose",
        help="Rule filtering mode: 'prose' suppresses noisy stylistic comma rules; 'strict' keeps all rules.",
    )
    parser.add_argument(
        "--engine",
        choices=VALID_ENGINES,
        default="lite",
        help=(
            "Checker engine: 'lite' (zero-JVM MPL-2.0 lexicon, default) "
            "or 'lt-http' (LanguageTool HTTP server, opt-in)."
        ),
    )
    parser.add_argument(
        "--apply-patches",
        type=Path,
        default=None,
        help="Apply JSON patches file and write back to --file (or stdout).",
    )
    args = parser.parse_args(argv)

    text = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
    if args.apply_patches:
        patches, perr = parse_json_patches(args.apply_patches.read_text(encoding="utf-8"))
        if perr is not None or patches is None:
            print(json.dumps({"error": perr}, ensure_ascii=False), file=sys.stderr)
            return 1
        res = apply_json_patches(text, patches)
        if args.file:
            args.file.write_text(res["text"], encoding="utf-8")
        else:
            sys.stdout.write(res["text"])
        summary = {k: v for k, v in res.items() if k != "text"}
        print(json.dumps(summary), file=sys.stderr)
        return 0

    source_text = args.source_file.read_text(encoding="utf-8") if args.source_file else None
    try:
        report = check_text_lt(
            text, source_text=source_text, remote_url=args.remote_url, mode=args.mode, engine=args.engine
        )
    except (LanguageToolError, FileNotFoundError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
