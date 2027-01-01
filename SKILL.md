---
name: ouioui-chocolatine-mcp
description: Draft, check, and surgically patch French (fr-FR) prose using the local OuiouiChocolatineMCP server (`check_fr`, `apply_patches`, and the `french-prose-workflow` prompt).
---

Workflow for producing clean, idiomatic French (`fr-FR`) prose using the **OuiouiChocolatineMCP** stdio server (pure Python stdlib, zero Java/Docker/network) while preserving the author's voice, register, and stylistic freedom.

## Steps

1. **Draft in bounded blocks (~400–800 words)**
   - Think and draft directly in French to keep syntax, prepositions, and idioms native.
   - Use standard French typography natively: guillemets `« »`, em-dashes `—`, cedillas `ç`, ligatures `œ`/`æ`, and accented capitals (`É`, `È`, `Ê`, `À`, `Ç`, `Œ`).
   - *Branch — multi-turn narrative or RP*: before writing the next turn, refresh a compact scene state (spatial layout, objects/clothing, character attributes, `tu`/`vous` register) so continuity holds across turns.

2. **Check the block with `check_fr`**
   - Call the MCP tool **`check_fr`** (`readOnlyHint: true`) on the draft block (`text`). Pass `source_text` when a brief or prior context defines proper nouns, acronyms, or technical terms to suppress.
   - `mode="prose"` (default) suppresses stylistic comma warnings and formal temporal idioms; `mode="strict"` enables them.
   - `engine="lite"` (default local engine, ~10 ms warm / 500 words) covers:
     - spelling, accents, cedillas, ligatures (`æ`/`œ`), productive prefixes, elisions including *h aspiré*;
     - EN/CJK/calque leaks and automatic suppression of repeated mid-sentence/ALL-CAPS source proper nouns and honorifics (`M.`, `Mme.`, `Dr.`);
     - determiner–noun & postposed adjective agreements, coordinated plurals, short-window subject–verb agreement, orphan participles, subjunctive triggers, core homophones, `-é`/`-er` confusions;
     - multi-token hyphens, lexical inversions, `fr-FR` regionalisms, pleonasms, institutional conventions, document-level `tu`/`vous` consistency, balanced parentheses/guillemets, and broken Markdown emphasis punctuation.
   - `engine="lt-http"` (opt-in with `remote_url`) calls a local LanguageTool `/v2/check` server for deep grammar passes and long-distance cross-clause agreements.
   - *Returns*: `word_count`, `error_count`, `errors_per_1k_words`, and `matches` (each with `rule`, `message`, `context`, `offset`, `length`, and `replacements`).

3. **Apply surgical micro-patches with `apply_patches`**
   - When `error_count == 0`, leave the block untouched.
   - When `error_count > 0`, inspect only the flagged spans and emit minimal JSON patches fixing genuine French errors:
     ```json
     [{"find": "unique 4-to-10-word span containing the error", "replace": "corrected span"}]
     ```
   - Never adopt a suggestion blindly when it does not fit the context, never emit no-op patches (`find == replace`), and leave stylistic false positives or invented proper nouns untouched (`[]` when every alert is a false positive).
   - Call **`apply_patches(text, patches)`**. Each `find` must be unique: ambiguous patterns are skipped and reported in `ambiguous_indexes` — widen `find` with surrounding words and retry.
   - Re-run `check_fr` once to confirm the fix (discard any patch that increases `error_count`).
   - *Branch — long documents (> 1 000 words)*: split on whole paragraphs (~600 words per block) and pass recurring proper nouns in `source_text`.
   - *Branch — multi-turn sessions*: append the patched block (not the raw draft) to conversation history.

## CLI Fallback (Optional)

Without an MCP client, the same local engine is callable directly:

```bash
python scripts/lt_check.py --engine lite --file draft.txt --source-file brief.txt
```

## Reference — Sampling & Patching Budget

- **Drafting pass**: standard creative or domain temperature (`0.55–0.70`, `min_p=0.05`).
- **Micro-patch pass**: low temperature (`0.20`), `presence_penalty=0.0`, reasoning budget ceiling **`1536` tokens**.
