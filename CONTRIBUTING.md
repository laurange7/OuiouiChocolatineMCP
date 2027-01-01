# Contribuer à OuiouiChocolatineMCP

Merci de contribuer à **OuiouiChocolatineMCP** ! Le projet vise un français de France (`fr-FR`) propre, déterministe et sans dépendance externe (Python stdlib pure, zéro GPL/LGPL).

## Périmètre

- **Langue** : français de France (`fr-FR`) uniquement pour le moment. Les variantes régionales (`fr-BE`, `fr-CH`, `fr-CA/QC`, etc.) ne sont pas ajoutées sans validation par des locuteurs natifs.
- **Zéro PII** : n'incluez jamais de noms réels, adresses e-mail, clés API, chemins personnels ou extraits de documents privés dans les issues, tests ou commits. Utilisez uniquement des phrases originales ou synthétiques.

## Signaler un faux positif ou un faux négatif

Ouvrez une issue via le formulaire [Faux positif / Faux négatif](.github/ISSUE_TEMPLATE/false-positive.yml) en précisant :

1. Le type (`Faux positif` ou `Faux négatif`).
2. La phrase exacte concernée (sans données personnelles).
3. L'identifiant de la règle retourné par `check_fr` (ou `aucune` pour un faux négatif).
4. Le comportement attendu.
5. Le mode (`prose` ou `strict`), le moteur (`lite` ou `lt-http`) et, si pertinent, `source_text`.

## Ajouter ou ajuster une règle dans `scripts/lite_rules.py`

1. Implémentez la règle en **clean-room** dans `run_lite_rules(...)` de `scripts/lite_rules.py` (n'importez jamais de règles XML GPL/LGPL-2.1).
2. Réutilisez les utilitaires existants (`morph_traits`, `plural_candidates`, `inflect_adjective`, `_match_case`, `_build_context`, `_is_elidable_target`, `_looks_like_url_or_time`) plutôt que d'en dupliquer.
3. Vérifiez que la règle ne se déclenche pas dans les segments protégés (code, URLs, noms propres, `source_text`) et respecte le mode `prose` vs `strict`.
4. Ajoutez au moins un cas de test positif (et, si risque d'hypercorrection, un cas protégé) dans `tests/mini_suite.json` et/ou `tests/test_mcp_server.py`.
5. Vérifiez que les `offset` et `length` retournés correspondent bien aux caractères de la chaîne d'entrée.

## Lancer les vérifications localement

Les mêmes contrôles que la CI (`.github/workflows/ci.yml`) :

```bash
# Lint (ruff)
uv run --with ruff ruff check scripts tests

# Tests unitaires et d'intégration (pytest)
uv run --with pytest pytest -v

# Mini-suite publique (rappel, faux positifs, Markdown, patchs ambigus)
uv run python scripts/run_mini_suite.py
```

Sans `uv`, vous pouvez exécuter directement `ruff check scripts tests`, `pytest -v` et `python scripts/run_mini_suite.py` dans votre environnement Python ≥ 3.11.

## Licences et DCO

- **Code** (`scripts/*.py`, `tests/*.py`, `SKILL.md`) : **Apache-2.0** (voir `LICENSE` et `NOTICE`).
- **Données** (`data/fr_words.txt.gz` : MPL-2.0 ; `data/fr_morph.txt.gz` : CC BY-SA 4.0) : conservez intactes les notices dans `data/`.
- En soumettant une contribution, vous certifiez (sur le principe du [Developer Certificate of Origin](https://developercertificate.org/)) que vous avez le droit de la publier sous la licence **Apache-2.0** (ou sous la licence applicable au fichier modifié). Vous pouvez ajouter une ligne `Signed-off-by: Prénom Nom <email>` à vos commits si vous le souhaitez.
