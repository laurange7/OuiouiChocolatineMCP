#!/usr/bin/env python3
"""Zero-Java, zero-network French spelling engine (`--engine lite`, Apache-2.0).

Pure Python stdlib engine backed by the bundled MPL-2.0 Grammalecte/Dicollecte
inflected word list (`data/fr_words.txt.gz`).
"""

from __future__ import annotations

import gzip
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
from lite_rules import (  # type: ignore[import-not-found]  # noqa: E402
    _ACRONYM_RE,
    _build_context,
    _match_case,
    run_lite_rules,
)

LITE_ENGINE_VERSION = "1.0.0"

def _resolve_data_dir() -> Path:
    here = Path(__file__).resolve().parent
    for candidate in (here.parent / "data", here / "ouioui_chocolatine_mcp_data" / "data"):
        if (candidate / "fr_words.txt.gz").exists():
            return candidate
    return here.parent / "data"


_DATA_DIR = _resolve_data_dir()
DEFAULT_LEXICON_PATH = _DATA_DIR / "fr_words.txt.gz"
DEFAULT_MORPH_PATH = _DATA_DIR / "fr_morph.txt.gz"
_ASCII_ALPHA = "abcdefghijklmnopqrstuvwxyz-"

# Productive French prefixes accepted before a valid lexicon stem (`len(stem) >= 4`).
_PRODUCTIVE_PREFIXES = (
    "contre", "pseudo", "cyber", "extra", "hyper", "infra", "inter", "intra",
    "macro", "micro", "multi", "proto", "quasi", "super", "supra", "trans",
    "ultra", "anti", "auto", "astro", "mono", "omni", "para", "poly", "post",
    "semi", "sous", "télé", "vice", "bio", "éco", "géo", "méga", "mini",
    "néo", "non", "pré", "pro", "sur",
)


def _load_morph_table(path: Path) -> dict[str, frozenset[str]]:
    if not path.exists():
        return {}
    opener = gzip.open if path.suffix == ".gz" else open
    morph: dict[str, frozenset[str]] = {}
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or "\t" not in line:
                continue
            word, raw_tags = line.split("\t", 1)
            morph[word] = frozenset(raw_tags.split(","))
    return morph

# Same tokenization regex as lt_check.py for consistent false-positive filtering.
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+(?:['’-][A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+)*")
_INLINE_MD_RE = re.compile(
    r"(\*\*|\*)([A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+)\1"
    r"|(?<![A-Za-z0-9À-ÖØ-öø-ÿ])(__|_)([A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+)\3"
)
_ORDINAL_SUFFIXES = frozenset(
    {
        "er", "ers", "re", "res", "e", "es",
        "ème", "èmes", "eme", "emes",
        "ère", "ères", "ere", "eres",
        "ième", "ièmes", "ieme", "iemes",
    }
)
_ELISION_PREFIX_RE = re.compile(
    r"^(?:jusqu|lorsqu|puisqu|quoiqu|presqu|quelqu|qu|[ldjnmsct])['’]",
    flags=re.IGNORECASE,
)

# Common single/short clitic or grammatical forms that may not appear standalone in base lexicon.
_EXTRA_VALID = frozenset(
    {
        "l", "d", "n", "s", "m", "t", "c", "j", "qu",
        "est-ce", "c'est", "qu'est", "qu'il", "qu'elle", "qu'on", "d'abord",
        "a", "à", "y", "où", "ça", "et", "ou", "ni",
    }
)


_FR_FOLD_TABLE = str.maketrans(
    {
        "à": "a", "â": "a", "ä": "a", "á": "a", "ã": "a", "å": "a",
        "é": "e", "è": "e", "ê": "e", "ë": "e",
        "î": "i", "ï": "i", "í": "i", "ì": "i",
        "ô": "o", "ö": "o", "ó": "o", "ò": "o", "õ": "o",
        "ù": "u", "û": "u", "ü": "u", "ú": "u",
        "ÿ": "y", "ý": "y",
        "ç": "c",
        "ñ": "n",
        "œ": "oe",
        "æ": "ae",
    }
)


def fold_french(word: str) -> str:
    """Lowercase, expand œ/æ ligatures, and strip French diacritics/cedilla for fast lookup."""
    s = word.lower()
    if s.isascii():
        return s
    translated = s.translate(_FR_FOLD_TABLE)
    if translated.isascii():
        return translated
    nfd = unicodedata.normalize("NFD", translated)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _damerau_levenshtein(a: str, b: str, max_dist: int = 2) -> int:
    """Bounded optimal string alignment distance (returns `max_dist + 1` when exceeded)."""
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return max_dist + 1
    if a == b:
        return 0
    prev_prev: list[int] | None = None
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        ca = a[i - 1]
        cur = [i] + [0] * lb
        row_min = i
        for j in range(1, lb + 1):
            cb = b[j - 1]
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (
                prev_prev is not None
                and i > 1
                and j > 1
                and ca == b[j - 2]
                and a[i - 2] == cb
            ):
                t = prev_prev[j - 2] + 1
                if t < val:
                    val = t
            cur[j] = val
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev_prev = prev
        prev = cur
    return prev[lb]


def _accent_weighted_cost(src: str, cand: str) -> float:
    """Tie-break candidates using lower penalty for diacritic/ligature differences."""
    ls = src.lower().replace("œ", "oe").replace("æ", "ae")
    lc = cand.lower().replace("œ", "oe").replace("æ", "ae")
    if ls == lc:
        return 0.0
    if len(ls) != len(lc):
        return float(_damerau_levenshtein(ls, lc, max_dist=3))
    score = 0.0
    for ch_s, ch_c in zip(ls, lc):
        if ch_s == ch_c:
            continue
        if fold_french(ch_s) == fold_french(ch_c):
            score += 0.25
        else:
            score += 1.0
    return score


def _edits1_ascii(word: str) -> set[str]:
    """Generate Norvig edit-distance-1 variants over ASCII lowercase + hyphen."""
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    deletes = [L + R[1:] for L, R in splits if R]
    transposes = [L + R[1] + R[0] + R[2:] for L, R in splits if len(R) > 1]
    replaces = [L + c + R[1:] for L, R in splits if R for c in _ASCII_ALPHA]
    inserts = [L + c + R for L, R in splits for c in _ASCII_ALPHA]
    return set(deletes + transposes + replaces + inserts)


_MASK_RE = re.compile(
    r"^[ \t]*(`{3,})[^\n]*\n.*?^[ \t]*\1`*[ \t]*$"  # backtick fenced block
    r"|^[ \t]*(~{3,})[^\n]*\n.*?^[ \t]*\2~*[ \t]*$"  # tilde fenced block
    r"|`[^`\n]+`"  # inline code
    r"|(?<=\])\([^)\s]*\)"  # Markdown link target
    r"|https?://[^\s)>\]]+",  # bare URL
    re.DOTALL | re.MULTILINE,
)


def mask_code_and_urls(text: str) -> str:
    """Blank fenced/inline code and URLs with spaces (newlines kept) so offsets stay exact."""
    if "`" not in text and "~~~" not in text and "://" not in text and "](" not in text:
        return text
    return _MASK_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def _strip_inline_md(text: str) -> tuple[str, list[int] | None]:
    """Strip inline Markdown emphasis markers while mapping cleaned indices back to `text`."""
    if "*" not in text and "_" not in text:
        return text, None
    skip: set[int] = set()
    for m_md in _INLINE_MD_RE.finditer(text):
        marker = m_md.group(1) or m_md.group(3)
        mlen = len(marker)
        skip.update(range(m_md.start(), m_md.start() + mlen))
        skip.update(range(m_md.end() - mlen, m_md.end()))
    if not skip:
        return text, None
    chars: list[str] = []
    idx_map: list[int] = []
    for i, ch in enumerate(text):
        if i not in skip:
            chars.append(ch)
            idx_map.append(i)
    return "".join(chars), idx_map


def _build_source_terms(source_text: str | None) -> frozenset[str]:
    if not source_text:
        return frozenset()
    norm = source_text.replace("’", "'").replace("‘", "'")
    terms: set[str] = set()
    for tok in _TOKEN_RE.findall(norm):
        terms.add(tok)
        stripped = _ELISION_PREFIX_RE.sub("", tok)
        if stripped and stripped != tok:
            terms.add(stripped)
        if tok.endswith("'s") and len(tok) > 2:
            terms.add(tok[:-2])
        if "-" in tok:
            terms.update(part for part in tok.split("-") if part)
    return frozenset(terms)


def _in_source_terms(tok: str, terms: frozenset[str]) -> bool:
    if not terms:
        return False
    if tok in terms:
        return True
    # Match Title-Case proper nouns written in ALL CAPS in the source (e.g. DELCROS -> Delcros).
    if tok and tok[0].isupper() and tok.upper() in terms:
        return True
    # Handle joined hyphenated proper nouns (e.g. Darmonville-Merval-Corbin from DARMONVILLE, MERVAL-CORBIN).
    if "-" in tok:
        parts = [p for p in tok.split("-") if p]
        if parts and all(_in_source_terms(p, terms) for p in parts):
            return True
    return False


_HONORIFIC_DOT_RE = re.compile(r"(?:^|[\s(«—])(?:M|MM|Mme|Mlle|Dr|Pr|Me|St|Ste)\.$")


def _infer_proper_nouns(spell_text: str, is_valid_fn: Any) -> frozenset[str]:
    """Infer repeated mid-sentence unknown proper nouns (>=2 occurrences) to reduce patch noise."""
    counts: dict[str, int] = {}
    for m in _TOKEN_RE.finditer(spell_text):
        tok = m.group(0).replace("’", "'")
        elided = _ELISION_PREFIX_RE.match(tok)
        stem = tok[elided.end() :] if elided else tok
        if len(stem) < 3 or not stem[0].isupper() or not any(ch.islower() for ch in stem):
            continue
        if is_valid_fn(stem):
            continue
        # Only count mid-sentence occurrences (not after start/newline/sentence-ending punct/dialogue dash),
        # while allowing title abbreviations ending with '.' (`M. Alary`, `Mme. Vauquelin`, `Dr.`).
        before = spell_text[: m.start()].rstrip(" \t\u00a0\u202f")
        if not before or (before[-1] in ".!?…\n:—«" and not (before[-1] == "." and _HONORIFIC_DOT_RE.search(before))):
            continue
        counts[stem] = counts.get(stem, 0) + 1
    return frozenset(k for k, v in counts.items() if v >= 2)


class LiteSpellSession:
    """Reusable in-memory French spelling session backed by an MPL-2.0 inflected lexicon."""

    def __init__(self, lexicon_path: Path | None = None) -> None:
        path = lexicon_path or DEFAULT_LEXICON_PATH
        if not path.exists():
            raise FileNotFoundError(
                f"French lite lexicon not found at {path}. "
                "Ensure data/fr_words.txt.gz is present inside the package."
            )
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as fh:
            raw_words = [line.strip().lower() for line in fh if line.strip()]

        word_set = set(raw_words)
        word_set.update(_EXTRA_VALID)
        self.words: frozenset[str] = frozenset(word_set)

        folded_map: dict[str, list[str]] = {}
        prefix3_map: dict[str, list[str]] = {}
        suffix3_map: dict[str, list[str]] = {}

        for w in self.words:
            fw = fold_french(w)
            folded_map.setdefault(fw, []).append(w)

        for fw, forms in folded_map.items():
            # Keep deterministic order for ties (accented/shorter forms preserved).
            forms.sort()
            if len(fw) >= 3:
                prefix3_map.setdefault(fw[:3], []).append(fw)
                suffix3_map.setdefault(fw[-3:], []).append(fw)

        self.folded_to_words: dict[str, tuple[str, ...]] = {
            k: tuple(v) for k, v in folded_map.items()
        }
        self._prefix3: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in prefix3_map.items()}
        self._suffix3: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in suffix3_map.items()}
        self._suggest_cache: dict[str, tuple[int, list[str]]] = {}
        self.morph: dict[str, frozenset[str]] = _load_morph_table(DEFAULT_MORPH_PATH) if lexicon_path is None else {}

    def is_valid_word(self, word: str) -> bool:
        """Return True if `word` (lowercase or with clitic elision/hyphen/productive prefix) is in the lexicon."""
        wl = word.lower().replace("’", "'")
        if wl in self.words:
            return True
        if "-" in wl:
            parts = wl.split("-")
            if all(p in self.words or self._is_valid_elided(p) or self._is_valid_prefixed(p) for p in parts if p):
                return True
        if self._is_valid_elided(wl):
            return True
        return self._is_valid_prefixed(wl)

    def _is_valid_prefixed(self, wl: str) -> bool:
        for pfx in _PRODUCTIVE_PREFIXES:
            if wl.startswith(pfx):
                stem = wl[len(pfx) :]
                if len(stem) >= 4 and stem in self.words:
                    return True
        return False

    def _is_valid_elided(self, wl: str) -> bool:
        stripped = _ELISION_PREFIX_RE.sub("", wl)
        return bool(stripped and stripped != wl and stripped in self.words)

    def suggest(self, word: str, limit: int = 3) -> list[str]:
        """Return up to `limit` ranked French spelling/accent replacement suggestions."""
        wl = word.lower().replace("’", "'")
        cached = self._suggest_cache.get(wl)
        if cached is not None and (cached[0] >= limit or len(cached[1]) >= limit):
            return [_match_case(word, s) for s in cached[1][:limit]]

        fw = fold_french(wl)
        # Key: folded_dist -> set of actual candidate word forms.
        candidates: dict[str, tuple[int, float, int, str]] = {}

        def _add_candidate(cand: str, fdist: int) -> None:
            if cand == wl:
                return
            score = (fdist, _accent_weighted_cost(wl, cand), abs(len(cand) - len(wl)), cand)
            prev = candidates.get(cand)
            if prev is None or score < prev:
                candidates[cand] = score

        # 1. Exact accent/cedilla/ligature fold match (distance 0 folded).
        if fw in self.folded_to_words:
            for cand in self.folded_to_words[fw]:
                _add_candidate(cand, 0)

        # 2. Norvig edit-distance-1 over folded forms (covers 1 typo + any accent diff).
        if len(candidates) < limit:
            for ed in _edits1_ascii(fw):
                forms = self.folded_to_words.get(ed)
                if forms:
                    for cand in forms:
                        _add_candidate(cand, 1)

        # 3. Distance-2 fallback only when no exact/distance-1 candidate exists.
        if not candidates and len(fw) >= 3:
            flen = len(fw)
            fw_set = frozenset(fw)
            seen_bfw: set[str] = set()
            for bucket in (self._prefix3.get(fw[:3], ()), self._suffix3.get(fw[-3:], ())):
                for bfw in bucket:
                    if bfw in seen_bfw or abs(len(bfw) - flen) > 2:
                        continue
                    seen_bfw.add(bfw)
                    # Fast necessary condition before running DP edit distance.
                    if len(fw_set.symmetric_difference(bfw)) > 4:
                        continue
                    d = _damerau_levenshtein(fw, bfw, max_dist=2)
                    if d <= 2:
                        for cand in self.folded_to_words[bfw]:
                            _add_candidate(cand, d)

        ranked = [entry[3] for entry in sorted(candidates.values())][:limit]
        prev = self._suggest_cache.get(wl)
        if prev is None or limit > prev[0]:
            self._suggest_cache[wl] = (limit, ranked)
        return [_match_case(word, s) for s in ranked]

    def infer_proper_nouns(self, text: str) -> frozenset[str]:
        """Infer repeated unknown proper nouns across a full document (useful before block chunking)."""
        spell_text, _ = _strip_inline_md(text)
        return _infer_proper_nouns(spell_text, self.is_valid_word)

    def check(
        self,
        text: str,
        *,
        source_text: str | None = None,
        mode: str = "prose",
    ) -> dict[str, Any]:
        """Check French text and return the same JSON report schema as `lt_check.check_text_lt`."""
        text = mask_code_and_urls(text)  # lt-http is untouched; only lite masks
        source_terms = _build_source_terms(source_text)
        rule_matches, covered_spans = run_lite_rules(
            text, words=self.words, source_terms=source_terms, mode=mode, morph=self.morph
        )
        matches: list[dict[str, Any]] = list(rule_matches)
        word_count = 0
        spell_text, idx_map = _strip_inline_md(text)
        inferred_proper_nouns = _infer_proper_nouns(spell_text, self.is_valid_word)
        all_source_terms = source_terms | inferred_proper_nouns if inferred_proper_nouns else source_terms

        for m in _TOKEN_RE.finditer(spell_text):
            raw_tok = m.group(0)
            norm_tok = raw_tok.replace("’", "'")
            orig_start = idx_map[m.start()] if idx_map is not None else m.start()
            orig_end = (idx_map[m.end() - 1] + 1) if idx_map is not None else m.end()
            word_count += 1

            # Skip numeric French ordinal suffixes (`1er`, `1re`, `2e`, `3ème`, `20es`).
            if orig_start > 0 and text[orig_start - 1].isdigit() and norm_tok.lower() in _ORDINAL_SUFFIXES:
                continue

            # Skip spelling check on tokens overlapping a span claimed by a specific rule.
            if covered_spans and any(orig_start < c_end and c_start < orig_end for c_start, c_end in covered_spans):
                continue

            # Ignore uppercase acronyms (`CNRS`, `PDF`, `HTTP`).
            if _ACRONYM_RE.fullmatch(raw_tok) and sum(ch != "-" for ch in raw_tok) >= 2:
                continue

            # Ignore proper nouns / terms present in `--source-file` or repeated mid-sentence.
            if _in_source_terms(norm_tok, all_source_terms):
                continue

            # Handle leading French clitic elision (`l'œuvre`, `d'Bréval`).
            elided_match = _ELISION_PREFIX_RE.match(norm_tok)
            if elided_match:
                stem = norm_tok[elided_match.end() :]
                raw_stem = raw_tok[elided_match.end() :]
                if not stem:
                    continue
                if _ACRONYM_RE.fullmatch(raw_stem) and sum(ch != "-" for ch in raw_stem) >= 2:
                    continue
                if _in_source_terms(stem, all_source_terms):
                    continue
                if self.is_valid_word(norm_tok) or self.is_valid_word(stem):
                    continue
                suggestions = self.suggest(raw_stem, limit=3)
                prefix = raw_tok[: elided_match.end()]
                repls = [f"{prefix}{s}" for s in suggestions]
            else:
                if self.is_valid_word(norm_tok):
                    continue
                repls = self.suggest(raw_tok, limit=3)

            matches.append(
                {
                    "rule": "FR_SPELLING_RULE",
                    "message": f"Faute d’orthographe possible : « {raw_tok} ».",
                    "context": _build_context(text, orig_start, orig_end),
                    "offset": orig_start,
                    "length": orig_end - orig_start,
                    "replacements": repls,
                }
            )

        per_1k = round(len(matches) * 1000.0 / word_count, 2) if word_count else 0.0
        return {
            "word_count": word_count,
            "error_count": len(matches),
            "errors_per_1k_words": per_1k,
            "matches": matches,
        }


_DEFAULT_SESSION: LiteSpellSession | None = None


def get_default_session(lexicon_path: Path | None = None) -> LiteSpellSession:
    """Return a lazily-initialized cached `LiteSpellSession` for repeated checks."""
    global _DEFAULT_SESSION
    if lexicon_path is not None:
        return LiteSpellSession(lexicon_path)
    if _DEFAULT_SESSION is None:
        _DEFAULT_SESSION = LiteSpellSession()
    return _DEFAULT_SESSION


def check_text_lite(
    text: str,
    *,
    source_text: str | None = None,
    mode: str = "prose",
    lexicon_path: Path | None = None,
) -> dict[str, Any]:
    """Run the zero-JVM French lite spelling checker using the cached lexicon session."""
    session = get_default_session(lexicon_path)
    return session.check(text, source_text=source_text, mode=mode)
