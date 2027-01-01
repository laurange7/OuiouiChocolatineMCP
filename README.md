# OuiouiChocolatineMCP

[![CI](https://github.com/laurange7/OuiouiChocolatineMCP/actions/workflows/ci.yml/badge.svg)](https://github.com/laurange7/OuiouiChocolatineMCP/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-green.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-stdio-purple.svg)](server.json)
[![Engine: lite-v1.0.0](https://img.shields.io/badge/engine-lite--v1.0.0-orange.svg)](pyproject.toml)
[![Zero Java / Docker](https://img.shields.io/badge/runtime-zero%20Java%20%2F%20Docker-brightgreen.svg)](#)
[![Glama MCP](https://glama.ai/mcp/servers/laurange7/OuiouiChocolatineMCP/badge)](https://glama.ai/mcp/servers/laurange7/OuiouiChocolatineMCP)

> Le serveur MCP local qui maintient un français de France (`fr-FR`) propre sur les LLM —
> **zéro Java, zéro Docker, zéro réseau, ~10 ms / 500 mots à chaud.**

Un serveur MCP en **Python stdlib pure** qui permet à n'importe quel LLM (local ou cloud) de vérifier et corriger chirurgicalement ses textes en français via deux outils (plus le prompt MCP `french-prose-workflow`) :

- **`check_fr`** (`readOnlyHint: true`) : orthographe, accents, cédilles, ligatures (`œ`/`æ`), élisions (*h aspiré*), accords courants, homophones, `tu`/`vous`, anglicismes/calques, idéogrammes Hanzi/CJK, guillemets & parenthèses. Retourne `offset` et `length` sur chaque alerte.
- **`apply_patches`** : applique des micro-patchs `[{"find", "replace"}]` sans réécrire tout le texte. Un `find` non unique n'est pas appliqué et est signalé dans `ambiguous_indexes`.

Le moteur a été calibré sur des corpus de **prose longue**, **documents administratifs**, **rapports** et **textes narratifs**. Couplé à la boucle de micro-patchs, il agit comme un **filet de sécurité déterministe** contre les fuites CJK/EN, les coquilles, les accords courants et les calques — **il ne remplace pas un modèle naturellement fluide en français** ni un entraînement dédié pour le style ou la syntaxe complexe.

---

## Exemple réel (`check_fr` → `apply_patches`)

Texte d'entrée : `"Il a manger la pomme, puis il a envoyé un email."`

1. Appel `check_fr` :

```json
{
  "word_count": 11,
  "error_count": 2,
  "errors_per_1k_words": 181.82,
  "matches": [
    {
      "rule": "FR_E_ER_CONFUSION",
      "message": "Terminaison en -é attendue : « manger » → « mangé » (après « a »).",
      "context": "Il a manger la pomme, puis il a env…",
      "offset": 5,
      "length": 6,
      "replacements": ["mangé"]
    },
    {
      "rule": "FR_SPELLING_RULE",
      "message": "Faute d’orthographe possible : « email ».",
      "context": "…me, puis il a envoyé un email.",
      "offset": 42,
      "length": 5,
      "replacements": ["émail", "e-mail", "mail"]
    }
  ]
}
```

2. Appel `apply_patches` avec :

```json
[
  {"find": "Il a manger la pomme", "replace": "Il a mangé la pomme"},
  {"find": "envoyé un email.", "replace": "envoyé un courriel."}
]
```

Réponse :

```json
{
  "text": "Il a mangé la pomme, puis il a envoyé un courriel.",
  "applied_count": 2,
  "unmatched_count": 0,
  "ambiguous_count": 0,
  "ambiguous_indexes": []
}
```

Un second appel `check_fr` sur le texte patché retourne `error_count: 0` et `matches: []`.

---

## Quickstart (FR)

Prérequis : **Python ≥ 3.11** (avec [`uv`](https://docs.astral.sh/uv/) ou [`pipx`](https://pipx.pypa.io/) — zéro dépendance externe).

Ajoutez ce bloc dans la configuration MCP de votre client (Antigravity, Claude Desktop, Cursor, etc.), **sans chemin absolu** :

```json
{
  "mcpServers": {
    "OuiouiChocolatineMCP": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/laurange7/OuiouiChocolatineMCP", "ouioui-chocolatine-mcp"]
    }
  }
}
```

Avec `pipx` :

```bash
pipx install git+https://github.com/laurange7/OuiouiChocolatineMCP
# puis command: "ouioui-chocolatine-mcp" dans la config MCP
```

En local depuis un clone du dépôt :

```bash
uvx --from . ouioui-chocolatine-mcp
```

Utilisation directe en CLI (sans MCP) :

```bash
python scripts/lt_check.py --engine lite --file draft.txt --source-file brief.txt
```

Test de fumée :

```bash
pytest tests/test_mcp_server.py -q
```

---

## Quickstart (EN)

**OuiouiChocolatineMCP** is a local, pure-stdlib Python MCP server (**zero Java, zero Docker, zero network**) that acts as a **deterministic safety net** for French (`fr-FR`) LLM outputs — catching CJK/English leaks, typos, missing accents/cedillas, elisions, common agreements, homophones, `tu`/`vous` drift, and calques. It is **not** a substitute for a fluent French model on style, creativity, or deep cross-clause syntax.

Requirements: **Python ≥ 3.11** (zero runtime dependencies).

Add this server to your MCP client config (no absolute path needed):

```json
{
  "mcpServers": {
    "OuiouiChocolatineMCP": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/laurange7/OuiouiChocolatineMCP", "ouioui-chocolatine-mcp"]
    }
  }
}
```

Or install globally with `pipx`:

```bash
pipx install git+https://github.com/laurange7/OuiouiChocolatineMCP
```

Exposed primitives:
- **`check_fr`** (read-only): checks `fr-FR` text (`mode="prose"` default or `"strict"`, `engine="lite"` default or opt-in `"lt-http"`). Returns `word_count`, `error_count`, `errors_per_1k_words`, and `matches` (with character `offset` and `length`).
- **`apply_patches`**: applies ordered unique `[{"find", "replace"}]` micro-patches without rewriting the whole block; ambiguous patterns are skipped and reported in `ambiguous_indexes`.
- **MCP prompt `french-prose-workflow`**: ready-to-use drafting and proofreading loop instructions.

Verify locally:

```bash
pytest tests/test_mcp_server.py -q
```

---

## Benchmarks qui s'améliorent (chiffres mesurés)

Mesures issues du dépôt d'évaluation source (moteur `lite-v1.0.0`, `--mode prose`, vs LanguageTool 6.8 HTTP et vs génération sans boucle) :

| Benchmark / corpus | Sans outil / avant | Avec `OuiouiChocolatineMCP` (`lite`) | Gain / constat |
| :--- | :---: | :---: | :--- |
| **Suite interne — rappel des fautes (`50` cas)** | `39/50` (`78,0 %`, pré-calibrage) | **`44/50` (`88,0 %`)** | **+10 pts** (devant LT 6.8 à `82,0 %`) |
| **Suite interne — `conjugation`** | `6/7` (`85,7 %`) | **`7/7` (`100,0 %`)** | **+14,3 pts** |
| **Suite interne — `tu_vous`** | `0/2` (`0,0 %`) | **`2/2` (`100,0 %`)** | **+100 pts** (LT 6.8 : `0/2`) |
| **Suite interne — FP segments protégés (`16`)** | `0/16` (`0,0 %`) | **`0/16` (`0,0 %`)** | Zéro hypercorrection |
| **GEC `akufeldt` (`n=100`, détection source)** | `44 %` | **`64 %`** | **+20 pts** |
| **GEC `multilingual_gec` (`n=100`, détection source)** | `47 %` | **`63 %`** | **+16 pts** |
| **GEC `fdemelo` (`n=100`, détection source)** | — | **`99 %`** | Couverture quasi totale |
| **300 phrases GEC (`qwen4` seul → `qwen4 + lite`)** | `165/300` (`55,0 %` EM) | **`168/300` (`56,0 %` EM)** | **+3 fixes, `0` régression** |
| **`FLORES-200` `EN→FR` (`n=250`, `chrF++`)** | `64,84` | **`64,86`** | `+0,02` (`3` vraies coquilles corrigées) |
| **`long_prose` (`6k / 24k / 64k`, `qwen4`)** | `160` alertes `lite` / `197` LT 6.8 | **`90 → 67` (`-25,6 %` post-patch)** / **`173` LT (`-12,2 %`)** | `0` rollback, `0` hypercorrection |
| **Latence médiane à chaud (`500` mots)** | `929–975 ms` (LT 6.8 HTTP) | **`9,99 ms`** | **~93× plus rapide** (lexique en RAM) |

---

## Ce que `OuiouiChocolatineMCP` ne fait **pas**

- **Il ne remplace pas un modèle fluide en français** : le style, le rythme, la créativité et le naturel dépendent du modèle, des paramètres d'échantillonnage et de la consigne.
- **Il n'améliore pas les benchmarks de QCM, de raisonnement ou de culture générale** (Global-MMLU FR, INCLUDE FR, BELEBELE `fra_Latn`, EuroEval FR, M-IFEval FR).
- **Accords très longue distance** : quelques accords complexes inter-propositions restent mieux couverts par `engine="lt-http"` en opt-in (`6/8` vs `2/8` sur la suite interne).
- **Périmètre linguistique** : conçu uniquement pour le **français de France (`fr-FR`)**.

---

## Statut & feuille de route

- **Projet en stabilisation** (`lite-v1.0.0`, implémentation Python stdlib). Le lexique est préchargé en arrière-plan pour que `initialize` réponde immédiatement sans bloquer le client MCP.
- **Suite prévue** : une fois la version Python stabilisée, portage envisagé en **Rust** (binaire autonome sans Python).

---

## Contribuer (faux positifs / faux négatifs)

Pour signaler une alerte erronée ou une faute manquée en `fr-FR`, ouvrez une issue à l'aide du formulaire [Faux positif / Faux négatif](.github/ISSUE_TEMPLATE/false-positive.yml) en indiquant la phrase, la règle déclenchée, la correction attendue, le mode (`prose` / `strict`) et le moteur (`lite` / `lt-http`).

### Topics GitHub recommandés

`mcp`, `mcp-server`, `model-context-protocol`, `french`, `fr-fr`, `proofreading`, `spellcheck`, `grammar-checker`, `llm`, `python`, `stdio`, `zero-dependencies`

---

## Licences

Ce dépôt n'embarque **ni GPL, ni LGPL-2.1**. Voici les licences applicables à chaque composant :

| Composant | Fichiers | Licence | Obligations clés |
| :--- | :--- | :--- | :--- |
| **Code du serveur & règles clean-room** | `scripts/*.py`, `SKILL.md`, `tests/*.py` | **`Apache-2.0`** | Conserver la notice de licence |
| **Lexique orthographique fléchi** (Dicollecte/Grammalecte Classique v7.5) | `data/fr_words.txt.gz` | **`MPL-2.0`** | Conserver `data/LICENSE-FR-LEXICON.txt` ; toute modification de ce fichier reste MPL-2.0 |
| **Table morphologique compacte** (dérivée de Lexique 3.83) | `data/fr_morph.txt.gz` | **`CC BY-SA 4.0`** | Conserver `data/LICENSE-FR-MORPH.txt`, citer les auteurs et partager toute modification de ce fichier sous CC BY-SA 4.0 |

---

## Crédits

- Lexique orthographique : [Dicollecte / Grammalecte](https://grammalecte.net/) (MPL-2.0).
- Base morphologique : New, B., Pallier, C., Brysbaert, M., Ferrand, L. (2004). *Lexique 2: A new French lexical database.* (Lexique 3.83, CC BY-SA 4.0).
