# Changelog

Toutes les modifications notables de **OuiouiChocolatineMCP** sont documentées dans ce fichier.

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et le projet respecte [Semantic Versioning](https://semver.org/lang/fr/).

## [1.0.0] — 2027-01-01 (`lite-v1.0.0`)

Première version stable de **OuiouiChocolatineMCP** (serveur MCP `stdio` local en Python stdlib pure, zéro Java, zéro Docker, zéro réseau).

### Ajouté

- **Moteur `lite-v1.0.0` (`scripts/lite_engine.py`, `scripts/lite_rules.py`, `scripts/lt_check.py`)** :
  - Vérification orthographique, morphosyntaxique et typographique `fr-FR` à partir de données GPL-free (`data/fr_words.txt.gz` — Dicollecte/Grammalecte v7.5 MPL-2.0 ; `data/fr_morph.txt.gz` — dérivé de Lexique 3.83 CC BY-SA 4.0).
  - Règles clean-room couvrant accents, cédilles, ligatures (`œ`/`æ`), élisions (*h aspiré*), accords courants, homophones, cohérence `tu`/`vous`, anglicismes/calques, idéogrammes Hanzi/CJK, guillemets et parenthèses.
  - Modes `prose` (défaut) et `strict`, et moteur `lt-http` en opt-in (`--engine lt-http`).
- **Serveur MCP `stdio` (`scripts/mcp_server.py`)** :
  - Démarrage non bloquant : le lexique est préchargé en arrière-plan afin que `initialize` réponde immédiatement sans ralentir le client MCP.
  - Outil `check_fr` annoté `readOnlyHint: true`, retournant `word_count`, `error_count`, `errors_per_1k_words` et `matches` avec `offset` et `length` en caractères.
  - Outil `apply_patches` avec garde contre les patchs ambigus : un motif `find` non unique n'est pas appliqué et est signalé dans `ambiguous_count` / `ambiguous_indexes`.
  - Prompt MCP `french-prose-workflow` (boucle de rédaction et de micro-patchs prête à l'emploi).
- **Masquage Markdown / code / URL** :
  - Protection des blocs de code clôturés (y compris les clôtures non fermées), du code inline et des URLs lors de l'analyse afin d'éviter les faux positifs techniques.
- **Empaquetage et distribution (`pyproject.toml`, `server.json`)** :
  - Installation sans chemin absolu via `uvx` ou `pipx` (point d'entrée `ouioui-chocolatine-mcp`, zéro dépendance runtime, Python ≥ 3.11).
  - Manifeste MCP `server.json` pour `io.github.laurange7/ouioui-chocolatine-mcp`.
- **Qualité, tests et CI** :
  - Mini-suite publique (`scripts/run_mini_suite.py`, `tests/mini_suite.json`) couvrant rappel, faux positifs protégés, Markdown technique et patchs (dont ambigus).
  - Suite `pytest` (`tests/test_mcp_server.py`, `tests/test_mini_suite.py`).
  - Workflow GitHub Actions (`.github/workflows/ci.yml`) sur `ubuntu-latest`, `macos-latest` et `windows-latest` × Python `3.11`, `3.12`, `3.13` (`ruff`, `pytest`, mini-suite publique, build wheel).
- **Documentation communautaire** :
  - `README.md` bilingue (FR/EN) avec badges CI, Python, licence Apache-2.0 et MCP, exemple `check_fr` → `apply_patches` et tableaux de mesures.
  - Formulaire d'issue [`.github/ISSUE_TEMPLATE/false-positive.yml`](.github/ISSUE_TEMPLATE/false-positive.yml) pour signaler faux positifs et faux négatifs.
  - `LICENSE` (Apache-2.0), `NOTICE` et notices de données (`data/LICENSE-FR-LEXICON.txt`, `data/LICENSE-FR-MORPH.txt`).
