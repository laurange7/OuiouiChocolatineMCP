# OuiouiChocolatineMCP

> Le serveur MCP local qui maintient un français de France (`fr-FR`) propre sur les LLM —
> **zéro Java, zéro Docker, zéro réseau, ~10 ms / 500 mots à chaud.**

Un serveur MCP en **Python stdlib pure** qui permet à n'importe quel LLM (local ou cloud) de vérifier et corriger chirurgicalement ses textes en français via deux outils :

- **`check_fr`** : orthographe, accents, cédilles, ligatures (`œ`/`æ`), élisions (*h aspiré*), accords courants, homophones, `tu`/`vous`, anglicismes/calques, idéogrammes Hanzi/CJK, guillemets & parenthèses.
- **`apply_patches`** : applique des micro-patchs `[{"find", "replace"}]` sans réécrire tout le texte.

Le moteur a été calibré et durci sur une suite de benchmarks publics et **privés** de **prose longue (`32k / 64k / 128k` de contexte)**, **documents administratifs**, **rapports sociaux**, **textes de loi** et longs contextes narratifs. Couplé à la boucle de micro-patchs, il **supprime le besoin d'entraîner un LoRA multilingue** sur des modèles comme **Qwen4** ou **Mistral 5** juste pour obtenir un français propre : il élimine les fuites d'anglicismes et d'idéogrammes Hanzi détectées en sortie.

---

## Benchmarks qui s'améliorent (chiffres mesurés)

Mesures issues du dépôt source `prosevf-bench` (moteur `lite-v1.0.0`, `--mode prose`, vs LanguageTool 6.8 HTTP et vs génération sans boucle) :

| Benchmark / corpus | Sans outil / avant | Avec `OuiouiChocolatineMCP` (`lite`) | Gain / constat |
| :--- | :---: | :---: | :--- |
| **Mode B — rappel des fautes (`50` cas)** | `39/50` (`78,0 %`, pré-calibrage) | **`44/50` (`88,0 %`)** | **+10 pts** (devant LT 6.8 à `82,0 %`) |
| **Mode B — `conjugation`** | `6/7` (`85,7 %`) | **`7/7` (`100,0 %`)** | **+14,3 pts** |
| **Mode B — `tu_vous`** | `0/2` (`0,0 %`) | **`2/2` (`100,0 %`)** | **+100 pts** (LT 6.8 : `0/2`) |
| **Mode B — FP segments protégés (`16`)** | `0/16` (`0,0 %`) | **`0/16` (`0,0 %`)** | Zéro hypercorrection |
| **GEC `akufeldt` (`n=100`, détection source)** | `44 %` | **`64 %`** | **+20 pts** |
| **GEC `multilingual_gec` (`n=100`, détection source)** | `47 %` | **`63 %`** | **+16 pts** |
| **GEC `fdemelo` (`n=100`, détection source)** | — | **`99 %`** | Couverture quasi totale |
| **300 phrases GEC (`qwen4` seul → `qwen4 + lite`)** | `165/300` (`55,0 %` EM) | **`168/300` (`56,0 %` EM)** | **+3 fixes, `0` régression** |
| **`FLORES-200` `EN→FR` (`n=250`, `chrF++`)** | `64,84` | **`64,86`** | `+0,02` (`3` vraies coquilles corrigées) |
| **`long_prose` (`6k / 24k / 64k`, `qwen4-unbound`)** | `160` alertes `lite` / `197` LT 6.8 | **`90 → 67` (`-25,6 %` post-patch)** / **`173` LT (`-12,2 %`)** | `0` rollback, `0` hypercorrection |
| **Latence médiane à chaud (`500` mots)** | `929–975 ms` (LT 6.8 HTTP) | **`9,99 ms`** | **~93× plus rapide** (lexique en RAM) |

---

## Ce que `OuiouiChocolatineMCP` ne fait **pas**

- **Il préserve la cohérence du français, mais n'améliore pas la qualité littéraire intrinsèque** : le style, le rythme, la créativité et le naturel restent fortement dépendants du modèle, de la température, du niveau de refus (*refusal*), et de la consigne.
- **Il n'améliore pas les benchmarks de QCM, de raisonnement ou de culture générale**, comme :
  - **Global-MMLU (FR)** — QCM multilingue et culture générale
  - **INCLUDE (FR)** — examens réels et connaissances natives
  - **BELEBELE (`fra_Latn`)** — compréhension fine de lecture
  - **EuroEval (FR)** — `AlloCiné`, `HellaSwag-fr`
  - **M-IFEval (FR)** — respect strict de contraintes d'instructions
- **Accords très longue distance** : quelques accords complexes inter-propositions restent mieux couverts par `--engine lt-http` en opt-in (`6/8` vs `2/8` sur Mode B).
- **Périmètre linguistique** : conçu uniquement pour le **français de France (`fr-FR`)**.

---

## Statut & feuille de route

- **Projet en cours de correction / stabilisation** (`lite-v1.0.0`, implémentation Python stdlib).
- **Vous relevez une erreur ou un faux positif ?** Ouvrez une *issue* ou signalez le passage concerné : chaque retour aide à durcir les règles avant le gel définitif.
- **Suite prévue** : une fois la version Python stabilisée, l'objectif est de porter le moteur en **Rust** (binaire autonome sans Python) pour réduire encore le temps de chargement.

---

## Installation (30 secondes)

Prérequis : **Python ≥ 3.11** (aucun `pip install` requis).

Ajoutez ce bloc dans la configuration MCP de votre client (Antigravity, Claude Desktop, Cursor, etc.) :

```json
{
  "mcpServers": {
    "OuiouiChocolatineMCP": {
      "command": "python",
      "args": ["/chemin/vers/OuiouiChocolatineMCP/scripts/mcp_server.py"]
    }
  }
}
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

## Licences (spécifiques au MCP — zéro GPL, zéro LGPL)

Le MCP n'a **pas** besoin des licences de dataset du benchmark (`CC-BY-4.0`) ni de `language-tool-python` (**GPL**) ni des règles XML de LanguageTool (**LGPL-2.1**). Voici uniquement ce qu'il embarque :

| Composant | Fichiers | Licence | Obligations clés |
| :--- | :--- | :--- | :--- |
| **Code du serveur & règles clean-room** | `scripts/*.py`, `SKILL.md`, `tests/*.py` | **`Apache-2.0`** | Conserver la notice de licence |
| **Lexique orthographique fléchi** (Dicollecte/Grammalecte Classique v7.5) | `data/fr_words.txt.gz` | **`MPL-2.0`** | Conserver `data/LICENSE-FR-LEXICON.txt` ; toute modification de ce fichier reste MPL-2.0 |
| **Table morphologique compacte** (dérivée de Lexique 3.83) | `data/fr_morph.txt.gz` | **`CC BY-SA 4.0`** | Conserver `data/LICENSE-FR-MORPH.txt`, citer les auteurs et partager toute modification de ce fichier sous CC BY-SA 4.0 |

---

## Crédits

- Lexique orthographique : [Dicollecte / Grammalecte](https://grammalecte.net/) (MPL-2.0).
- Base morphologique : New, B., Pallier, C., Brysbaert, M., Ferrand, L. (2004). *Lexique 2: A new French lexical database.* (Lexique 3.83, CC BY-SA 4.0).
