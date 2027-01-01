---
name: french-prose-craft
description: Draft, polish, or sustain high-quality French prose (professional notes, essays, long-form writing, multi-turn narrative/RP, or proofreading) using a tight LanguageTool FR + surgical micro-patch loop.
---

General-purpose workflow for producing clean, idiomatic French (`fr-FR`) prose across any domain while preserving the author's voice, register, and stylistic freedom.

## Steps

1. **Draft in bounded blocks (~400–800 words)**
   - Think and draft directly in French to keep syntax, prepositions, and idioms native.
   - Use standard French typography natively: guillemets `« »`, em-dashes `—`, cedillas `ç`, ligatures `œ`/`æ`, and accented capitals (`É`, `È`, `Ê`, `À`, `Ç`, `Œ`).
   - *Branch — multi-turn narrative or RP*: before writing the next turn, refresh a compact scene state (spatial layout, objects/clothing, character attributes, `tu`/`vous` register) so continuity holds across turns.
   - *Done when*: the current block fulfills the prompt's substance and register.

2. **Run deterministic French check on the block**
   - Run `scripts/lt_check.py` (pure Python stdlib, GPL-free). Pass `--source-file` when a brief or prior context defines proper nouns/technical terms, and `--mode strict` to include stylistic comma rules (`DEBUT_PHRASE_VIRGULE`) and formal temporal idioms (`FR_D_ICI_A`, e.g. `d'ici à 2027`) — default `--mode prose` suppresses them:
     - **`--engine lite` (default — zero-JVM local engine)** — embedded MPL-2.0 French inflected lexicon + Lexique 3.83 morphological agreement table (`fr_morph.txt.gz`, CC BY-SA 4.0) with no Java, no network, and no GPL. Clean-room Apache-2.0 rules (no LGPL-2.1 LanguageTool XML) cover:
       - **Spelling & morphology**: accents, cedillas (`FR_CEDILLA_RULE`), ligatures (`æ`/`œ`), productive prefixes, elisions including *h aspiré* (`FR_ELISION_RULE`), determiner–noun agreement (`FR_AGREEMENT_RULE`, incl. N/V homographs after unambiguous determiners and elided `Cet`), EN/CJK/calque leaks, and automatic suppression of repeated mid-sentence, ALL-CAPS source proper nouns, and honorifics (`M.`, `Mme.`, `Dr.`).
       - **Extended rules (Tickets `12`–`19`)**: postposed `nom + adjectif` agreement & coordinated plurals (`FR_AGREEMENT_RULE`); multi-token hyphens (`FR_MULTITOKEN_HYPHEN`), lexical inversions (`FR_LEXICAL_INVERSION`), `fr-FR` regionalisms (`FR_REGIONALISM_FR_FR`), and pleonasms (`FR_PLEONASM`); institutional conventions (`FR_MINISTERE_CASSE`, and `FR_D_ICI_A` under `--mode strict`); short-window subject–verb agreement (`FR_SUBJECT_VERB_AGREEMENT`) & orphan participles (`FR_ORPHAN_PARTICIPLE`); 12 core homophones (`FR_HOMOPHONE_CORE`) & `-é`/`-er` confusion (`FR_E_ER_CONFUSION`); subjunctive triggers (`FR_SUBJUNCTIVE_TRIGGER`) & extended `FR_SE_INFINITIVE`; document-level `tu`/`vous` consistency (`FR_TU_VOUS_CONSISTENCY`); balanced parentheses/guillemets (`FR_UNBALANCED_PAREN`, `FR_UNBALANCED_GUILLEMET`) & broken Markdown emphasis punctuation (`FR_MD_EMPHASIS_PUNCT`).
       - **Benchmark vs LanguageTool 6.8 HTTP (`prose` mode, `2026-12-27`)**: **88.0%** Mode B recall (`44/50`) vs **82.0%** (`41/50`), **0.0%** protected-span FP (`0/16`), **9.99 ms** median warm latency / 500 words (**~0.96 s** / `955.17 ms` cold lexicon load on a one-shot CLI invocation — **~93×** faster than `lt-http` at `928.96 ms`–`974.93 ms`). Residual blind spots where `--engine lt-http` remains useful: long-distance or complex cross-clause `agreement` (`2/8` vs `6/8` on Mode B) and deep syntactic/grammar passes:
       ```bash
       python scripts/lt_check.py --engine lite --file draft.txt --source-file brief.txt
       ```
     - **`--engine lt-http` (opt-in deep grammar backend)** — HTTP client against a local or Docker LanguageTool `/v2/check` server (`http://localhost:8010` or `$LT_URL`). Opt in to `--engine lt-http` for dense formal grammar passes (e.g. legal/administrative texts, final proofreading) where long-distance/cross-clause agreement recall (`6/8` vs `2/8` on Mode B) or deep grammar rules matter:
       ```bash
       python scripts/lt_check.py --engine lt-http --file draft.txt --source-file brief.txt --remote-url http://localhost:8010
       ```
   - *Done when*: you have the JSON list of filtered `matches` (acronyms, source proper nouns, repeated proper nouns, and `l'æ`/`l'œ` elisions are already excluded).

3. **Apply surgical micro-patches (`[{"find", "replace"}]`)**
   - When `error_count == 0`, keep the block untouched.
   - When `error_count > 0`, inspect only the flagged spans and emit minimal JSON patches fixing genuine French errors (spelling, corrupted tokens, involuntary anglicisms, agreement, conjugation, missing cedilla, elision including *h aspiré*, broken punctuation):
     ```json
     [{"find": "unique 4-to-10-word span containing the error", "replace": "corrected span"}]
     ```
   - Never adopt a checker suggestion blindly when it does not fit the sentence context (reconstruct the intended French word from context instead), never emit no-op patches (`find == replace`), and leave stylistic false positives and invented proper nouns untouched (`[]` when every alert is a false positive).
   - Apply patches with `scripts/lt_check.py --file draft.txt --apply-patches patches.json` and re-run step 2 once to confirm the fix (when using `polish_text_with_lt`, patches that increase `error_count` are rolled back automatically).
   - *Branch — long documents (> 1 000 words)*: split on whole paragraphs (~600 words per block) and propagate document-level inferred proper nouns (`LiteSpellSession.infer_proper_nouns(full_text)`) into `source_text` / `--source-file` so recurring character or place names appearing once in a block do not trigger spurious alerts.
   - *Branch — multi-turn sessions*: append the patched block (not the raw draft) to conversation history before generating the next turn to stop error contagion.
   - *Done when*: every genuine spelling, morphology, or grammar error flagged by LanguageTool FR is resolved with zero unintended edits.

## Reference — Sampling & Patching Budget

- **Drafting pass**: standard creative or domain temperature (`0.55–0.70`, `min_p=0.05`). Lowering to `0.55` reduces raw token corruption; the live micro-patch loop allows higher creative temperature (`0.70`) while keeping final error density low.
- **Micro-patch pass**: low temperature (`0.20`), `presence_penalty=0.0`, reasoning budget ceiling **`1536` tokens** — simple blocks naturally finish in ~50–350 reasoning tokens with minimal latency, while the `1536` cap prevents budget truncation on dense or ambiguous blocks (previously observed at `1024` tokens on `long_prose`).
