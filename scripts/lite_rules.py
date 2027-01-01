#!/usr/bin/env python3
"""High-precision deterministic French rules for `--engine lite` (Apache-2.0).

Pure Python stdlib rules targeting recurring LLM prose errors in `fr-FR`:
- Invalid elisions (with `h` aspiré exceptions and native `æ`/`œ` ligature safety)
- Missing cedillas on `-cer` verb forms (verified against the MPL-2.0 lexicon)
- French typography (straight quotes, spacing before `; : ? !`)
- Intrusive CJK, English leaks, and high-precision anglicism calques
- Agreement/conjugation slips (`vous` + 2sg verb, `qui/il/elle/on/ils/elles se` + `-er` infinitive)
- Multi-token hyphenations, lexical inversions (`rendu compte`), `fr-FR` numeric regionalisms, and pleonasms
- Institutional conventions (capitalized ministerial domains, `d'ici à <année/mois>` in `strict` mode)
- Optional stylistic comma rule enabled only in `strict` mode
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Shared regexes exported to lite_engine.py and lt_check.py for consistent filtering.
_ACRONYM_RE = re.compile(r"(?=[A-ZÀ-ÖØ-ÞŒÆ0-9-]*[A-ZÀ-ÖØ-ÞŒÆ])[A-ZÀ-ÖØ-ÞŒÆ0-9][A-ZÀ-ÖØ-ÞŒÆ0-9-]{1,}")

# Common French words beginning with `h` aspiré (no elision / no contraction before them).
H_ASPIRE_WORDS = frozenset(
    {
        "hache", "haches", "hachoir", "haie", "haies", "haine", "haines",
        "haineux", "haineuse", "haletant", "hall", "halls", "halle", "halles",
        "halo", "halos", "halte", "hamac", "hamacs", "hamburger", "hamburgers",
        "hameau", "hameaux", "hanche", "hanches", "handicap", "handicaps",
        "handicapé", "handicapée", "hangar", "hangars", "hante", "hanté",
        "hantée", "harangue", "harassant", "harceleur", "harcèlement", "hardi",
        "hardie", "harem", "hareng", "haricot", "haricots", "harnais", "harpe",
        "harpes", "hasard", "hasards", "hasardeux", "hâte", "hausse",
        "hausses", "haut", "haute", "hauts", "hautes", "hauteur", "hauteurs",
        "hautain", "havre", "havres", "hernie", "hérisson", "hérissons",
        "héron", "hérons", "héros", "hêtre", "hêtres", "heurt", "heurts", "hibou", "hiboux",
        "hideux", "hideuse", "hiérarchie", "hiérarchies", "hissé", "hissée",
        "hockey", "hollandais", "hollandaise", "homard", "homards", "honte",
        "hontes", "honteux", "honteuse", "hoquet", "horde", "hordes", "hors",
        "hotte", "housse", "housses", "hublot", "hublots", "huée", "huées",
        "huit", "huitième", "huitièmes", "hululement", "huppé", "hurlement",
        "hurlements", "hussard", "hutte", "huttes",
    }
)

# Other vowel-/y-/w-initial words that block elision in standard French.
NO_ELISION_WORDS = frozenset(
    {
        "un", "une", "onze", "onzième", "oui", "ouistiti", "uhlan",
        "yaourt", "yaourts", "yacht", "yachts", "yoga", "yoyo", "yole", "yoles",
        "watt", "watts", "whisky", "whiskies",
    }
)

# Verbs / clitics after `de le` or `à le` where `le` is a pronoun (`de le faire`, `à le voir`).
_PRONOUN_FOLLOW_WORDS = frozenset(
    {
        "faire", "voir", "dire", "prendre", "mettre", "savoir", "pouvoir",
        "devoir", "croire", "lire", "écrire", "suivre", "rendre", "tenir",
        "venir", "aller", "être", "avoir", "boire", "connaître", "comprendre",
        "entendre", "attendre", "répondre", "perdre", "vendre", "défendre",
        "construire", "détruire", "conduire", "produire", "réduire", "traduire",
        "vivre", "suivre", "ouvrir", "offrir", "souffrir", "couvrir", "courir",
        "partir", "sortir", "dormir", "servir", "sentir", "mentir", "tenir",
        "lui", "leur", "en", "y", "ne", "pas", "plus", "bien", "mal", "mieux",
        "tout", "rien", "même",
    }
)

_VOWEL_CHARS = frozenset("aàâäeéèêëiîïoôöuùûüyæœ")

# 1. Invalid elisions: `le`/`la`/`du`/`au` before vowel or `h` muet; `de le`/`à le` before nouns.
_ELISION_DET_RE = re.compile(
    r"(?<![\w'-])\b(le|la|du|au)\s+([a-zà-öø-ÿœæ][a-zà-öø-ÿœæ'’-]*)\b",
    flags=re.IGNORECASE,
)
_DE_A_LE_RE = re.compile(
    r"(?<![\w'-])\b(de|à)\s+(le|les)\s+([a-zà-öø-ÿœæ][a-zà-öø-ÿœæ'’-]*)\b",
    flags=re.IGNORECASE,
)

# 2. Missing cedilla on `-cer` verb forms (only flagged if original NOT in lexicon and `ç` form IS).
_CER_CANDIDATE_RE = re.compile(
    r"\b([A-Za-zÀ-ÖØ-öø-ÿ]+)c(ait|aient|ais|ant|ames|ates|ât|asse|asses|assent|assions|assiez|ons)\b"
)

# 3. Typography rules.
_STRAIGHT_QUOTES_RE = re.compile(r'(?<![=:\\])"([^"\n]{2,160})"')
_MISSING_SPACE_PUNCT_RE = re.compile(r"(?<=[^\s\d«([\-/\\:;?!.,…])([;:?!])(?![;:?!.\w/])")
# Stylistic comma rule (strict mode only).
_STRICT_COMMA_START_RE = re.compile(
    r"(?:^|[.!?…]\s+)(Enfin|Cependant|Toutefois|Néanmoins|Pourtant|Par\s+conséquent)\s+(?=[a-zà-öø-ÿœæ])"
)

# 4. Intrusive CJK, English leaks, and anglicism calques.
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_INTRUSIVE_EN_RE = re.compile(
    r"\b(?:actually|eventually|however|therefore|moreover|furthermore|nevertheless|indeed|"
    r"meanwhile|although|because|through|without|between|something|everything|nothing|"
    r"winter|thesis|academy|schedule|feedback|deadline|workflow|brainstorming)\b",
    flags=re.IGNORECASE,
)
_FR_CALQUE_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsupporter\s+une\s+id[eé]e\b", flags=re.IGNORECASE), "soutenir une idée"),
    (re.compile(r"\bfaire\s+(?:du\s+)?sens\b", flags=re.IGNORECASE), "avoir du sens"),
    (re.compile(r"\bfait\s+(?:du\s+)?sens\b", flags=re.IGNORECASE), "a du sens"),
    (re.compile(r"\ben\s+charge\s+de\b", flags=re.IGNORECASE), "chargé de"),
    (re.compile(r"\bd[eé]finitivement\s+(oui|non|vrai|faux)\b", flags=re.IGNORECASE), "assurément"),
    (re.compile(r"\b[eê]tre\s+suppos[eé]\s+de\b", flags=re.IGNORECASE), "être censé"),
    (re.compile(r"\bsur\s+une\s+base\s+r[eé]guli[eè]re\b", flags=re.IGNORECASE), "régulièrement"),
    (re.compile(r"\b[aà]\s+la\s+fin\s+de\s+la\s+journ[eé]e\b", flags=re.IGNORECASE), "au bout du compte"),
    (re.compile(r"\bdans\s+un\s+futur\s+proche\b", flags=re.IGNORECASE), "prochainement"),
    (re.compile(r"\bd['’]un\s+bas\s+en\s+haut\b", flags=re.IGNORECASE), "de bas en haut"),
)
_ADRESSER_CALQUE_RE = re.compile(
    r"\b(adresser)\s+("
    r"(?:un|une|ce|cet|cette|ces|le|la|les|mon|ma|mes|son|sa|ses|notre|nos|votre|vos|leur|leurs)\s+"
    r"(?:probl[eè]mes?|sujets?|points?|difficult[eé]s?|enjeux?|questions?(?!\s+(?:à|au|aux)\b))"
    r")\b",
    flags=re.IGNORECASE,
)

# 6. Accented capital starters (`À`, `Ça`, `Êtes`, interrogative `Où`).
_SENT_START_PREFIX = r"(?:^|[.!?…]\s+|\n+|«[\s\u00a0]+)"
_CAP_A_RE = re.compile(
    _SENT_START_PREFIX
    + r"(A)(?=\s+(?:"
    r"l['’]|la|le|les|ce|cet|cette|ces|"
    r"mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leur|leurs|"
    r"un|une|des|tout|tous|toute|toutes|chaque|quelque|quelques|aucun|aucune|plusieurs|"
    r"tel|telle|tels|telles|peine|propos|présent|demain|hier|midi|minuit|bientôt|jamais|"
    r"nouveau|vrai|tort|raison|droite|gauche|travers|côté|partir|compter|défaut|moins|"
    r"voir|savoir|noter|dire|lire|faire|retenir|suivre|prendre"
    r")(?:\b|(?<=['’])))"
)
_CAP_CA_RE = re.compile(
    _SENT_START_PREFIX
    + r"(Ca)(?=\s+(?:"
    r"n['’]|ne|va|fait|faisait|fera|se|peut|pouvait|doit|devait|veut|voulait|suffit|"
    r"y|me|te|lui|nous|vous|leur|paraît|semble|reste|tient|marche|fonctionne|"
    r"arrive|vient|commence|continue|dépend|change|passe|donne|met|prend|rend|"
    r"est|était|sera|serait|a|avait|aura|aurait"
    r")(?:\b|(?<=['’])))"
)
_CAP_ETES_RE = re.compile(r"\b(Etes(?:-vous)?)\b")
_BAD_CONTRACT_RE = re.compile(r"\b(du|au)\s+(la\b|les\b|l['’])", flags=re.IGNORECASE)
_DU_PLUS_RE = re.compile(
    r"(?:^|(?<=[.!?…]\s)|(?<=\n))(du)\s+(plus)(?=\s*[,;:])",
    flags=re.IGNORECASE,
)
_CAP_I_TYPO_RE = re.compile(
    _SENT_START_PREFIX + r"(I)(?=\s+(?!et\b|ou\b)[a-zà-öø-ÿœæ]{3,}\b)"
)
_MA_TA_SA_RE = re.compile(
    r"\b(ma|ta|sa)\s+([A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+(?:-[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ]+)*)\b",
    flags=re.IGNORECASE,
)
_ORPHAN_NEG_RE = re.compile(
    r"(?<!\w)['’](ai|as|a|avons|avez|ont|est|es|était|étaient|avait|avaient|aura|aurait|peut|peux|veut|veux|sait|sais|doit|dois|fait|fais|va|vais)\s+(pas|plus|jamais|rien|point|gu[eè]re)\b",
    flags=re.IGNORECASE,
)

_H_ASPIRE_ELISION_RE = re.compile(
    r"(?<![\w'-])\b([ldq]u?['’])(h[a-zà-öø-ÿœæ]+)\b",
    flags=re.IGNORECASE,
)

# 7. Local determiner-noun agreement using compact Lexique383 morph tags (pure nouns + unambiguous-det N/V homographs).
_DET_NOUN_RE = re.compile(
    r"\b(un|une|le|la|les|du|au|des|ce|cet|cette|ces|tout|toute|mon|ton|son|ma|ta|sa|mes|tes|ses|nos|vos|leurs|chaque|plusieurs|quelques)\s+"
    r"([a-zà-öø-ÿœæ]+(?:-[a-zà-öø-ÿœæ]+)*)\b",
    flags=re.IGNORECASE,
)
# Exclude `tout` (also an indefinite subject pronoun before 3sg verbs: "Tout porte à croire", "tout marche").
_UNAMBIGUOUS_DETS = frozenset(
    {"un", "une", "ce", "cet", "cette", "toute", "mon", "ton", "son", "ma", "ta", "sa", "chaque"}
)
_CLITIC_PREV_WORDS = frozenset(
    {
        "je", "j'", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles",
        "ne", "n'", "se", "s'", "me", "m'", "te", "t'", "lui", "leur", "y", "en",
        "qui", "que", "qu'", "l'", "c'", "ce", "d'",
    }
)
_MASC_SG_DETS = {
    "un": "une", "le": "la", "du": "de la", "au": "à la", "tout": "toute",
    "mon": "ma", "ton": "ta", "son": "sa", "ce": "cette", "cet": "cette",
}
_FEM_SG_DETS = {"une": "un", "la": "le", "toute": "tout", "ma": "mon", "ta": "ton", "sa": "son", "cette": "ce"}
_COMPOUND_NUM_ET_RE = re.compile(
    r"\b(?:vingt|trente|quarante|cinquante|soixante|cent|cents|mille)[\s-]+et(?:\s+|-)$",
    flags=re.IGNORECASE,
)
_SG_DETS = _UNAMBIGUOUS_DETS | {"le", "la", "tout"}
_PL_DETS = frozenset({"aux", "les", "des", "ces", "mes", "tes", "ses", "nos", "vos", "leurs", "plusieurs", "quelques"})
_AL_S_EXCEPTIONS = frozenset(
    {
        "aval", "bal", "banal", "bancal", "cal", "carnaval", "cérémonial",
        "chacal", "choral", "étal", "fatal", "festival", "final", "glacial",
        "jovial", "natal", "naval", "pal", "récital", "régal", "serval", "tonal",
    }
)
_EU_AU_S_EXCEPTIONS = frozenset({"bleu", "émeu", "lieu", "pneu", "landau", "sarrau", "beu"})
_AMBIGUOUS_ADJ_POS = frozenset({"V", "P", "C", "D", "O", "R", "I"})
_BARE_PREPS = frozenset({"de", "d'", "en", "à", "sans", "par", "pour", "avec"})
_CLAUSE_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿŒœÆæ0-9]+(?:['’-][A-Za-zÀ-ÖØ-öø-ÿŒœÆæ0-9]+)*")
_GAP_SPACE_RE = re.compile(r"[ \t\u00a0\u202f]+")
_INVARIABLE_NUMBER_NOUNS = frozenset(
    {
        "fois", "avis", "bois", "mois", "poids", "corps", "pays", "cours",
        "discours", "parcours", "concours", "secours", "recours", "temps",
        "printemps", "sens", "fils", "cas", "bras", "tas", "pas", "dos", "os",
        "héros", "tiers", "univers", "travers", "vers", "succès", "procès", "progrès",
        "accès", "excès", "décès", "congrès", "abcès", "cyprès", "palais",
        "relais", "marais", "sursis", "tamis", "tapis", "vernis", "radis",
        "souris", "brebis", "puits", "chassis", "châssis", "croquis", "permis",
        "compromis", "logis", "débris", "coloris", "devis", "paradis", "voix",
        "croix", "noix", "choix", "taux", "paix", "flux", "gaz", "nez", "riz",
        "prix", "rébus", "virus", "corpus", "consensus", "processus", "campus",
        "cursus", "bonus", "malus", "terminus", "oasis",
    }
)
_MONTH_NAMES = frozenset(
    {
        "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
    }
)
_NON_HEAD_EXCLUDES = frozenset({"plus", "moins", "mieux", "autre", "autres"})
_MULTIPLIER_PREV = frozenset(
    {
        "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
        "onze", "douze", "quinze", "vingt", "trente", "quarante", "cinquante",
        "cent", "cents", "mille", "plusieurs", "quelques",
    }
)
_CAP_OU_INTERROG_RE = re.compile(
    _SENT_START_PREFIX
    + r"(Ou)(?=\s+(?:"
    r"est-ce\b|est-|sont-|va-|vont-|allez-|allons-|vas-|sommes-|êtes-|faut-|peut-|peuvent-|"
    r"pouvez-|dois-|doit-|devons-|devez-|"
    r"se\s+(?:trouve|trouvent|situe|situent|passe|passent|cache|cachent)\b|qu['’]"
    r")[^.!?…]*\?)"
)

# 7. High-precision French homophone / syntax / confusion pairs.
_QUAND_AU_RE = re.compile(
    r"\b(quand)\s+(au|aux|à\s+la|à\s+l['’])"
    r"(?!\s*(?:printemps|automne|soir|matin|midi|minuit|loin|moment|bout|cours|début|"
    r"fond|travers|lendemain|aube|crépuscule|nuit|lever|coucher)\b)",
    flags=re.IGNORECASE,
)
_A_TORD_RE = re.compile(
    r"\b(a|à|avoir|eu|avait|avais|avions|aviez|avaient|ont|avons|avez|aura|aurait)\s+(tord)\b",
    flags=re.IGNORECASE,
)
_TORD_SUBJECT_PREV = frozenset({"il", "elle", "on", "tu", "qui", "ne", "n'", "qu'"})
_DAVANTAGE_DE_RE = re.compile(
    r"\b(d['’]avantage)\s+(de|d['’])",
    flags=re.IGNORECASE,
)
_DAVANTAGE_PREV_EXCLUDE = frozenset({"pas", "plus", "aucun", "point", "moins", "autant", "guère"})
_SENSE_INF_RE = re.compile(
    r"\b(?:suis|es|est|sommes|êtes|sont|étais|était|étions|étiez|étaient|"
    r"fus|fut|fûmes|fûtes|furent|serai|seras|sera|serons|serez|seront|"
    r"serais|serait|serions|seriez|seraient|sois|soit|soyons|soyez|soient|être|été)\s+"
    r"(?:(?:pas|plus|jamais|vraiment|bien|encore|toujours|même)\s+)?"
    r"(sens[eé]e?s?)\s+"
    r"(?:(?:se|ne|le|la|les|lui|leur|y|en|nous|vous)\s+|(?:l|m|t|s)['’])?"
    r"([a-zà-öø-ÿ]{3,}(?:er|ir|re|oir))\b",
    flags=re.IGNORECASE,
)
_PALLIER_PREP_RE = re.compile(
    r"\b(pall(?:ier|iant|iée?s?|ie[sz]?|ient|ions|iait|iaient|iera|ieront))\s+"
    r"(à\s+la|à\s+l['’]|à|au|aux)(?=\s|$)",
    flags=re.IGNORECASE,
)
_SE_RAPPELER_DE_RE = re.compile(
    r"\b(me|te|se|nous|vous|(?:m|t|s)['’])\s*"
    r"(?:(?:est|sont|était|étaient|suis|sommes|êtes|sera|serait)\s+)?"
    r"(rappel(?:er|le|les|lons|lez|lent|lait|laient|lera|leront|lé|lée|lés|lées|lant))\s+"
    r"(de|d['’])\s*"
    r"(?=(?:ce|cet|cette|ces|le|la|les|un|une|son|sa|ses|mon|ma|mes|ton|ta|tes|"
    r"notre|nos|votre|vos|leur|leurs|l['’]|tout|tous|toute|toutes|cela|ça|"
    r"lui|elle|eux|elles|toi|moi|nous|vous)\b)",
    flags=re.IGNORECASE,
)
_AVOIR_EUT_RE = re.compile(
    r"\b(ai|as|a|avons|avez|ont|avais|avait|avions|aviez|avaient|"
    r"aurai|auras|aura|aurons|aurez|auront|aurais|aurait|aurions|auriez|auraient|"
    r"aie|aies|ait|ayons|ayez|aient|avoir|ayant)\s+"
    r"(?:(?:pas|plus|jamais|bien|déjà|encore|toujours|même|vraiment)\s+)?"
    r"(eut)\b",
    flags=re.IGNORECASE,
)

# 5. Agreement/conjugation slips observed in LLM French prose.
_VOUS_2SG_FIXES: dict[str, str] = {
    "es": "êtes",
    "as": "avez",
    "vas": "allez",
    "fais": "faites",
    "dis": "dites",
    "peux": "pouvez",
    "veux": "voulez",
    "sais": "savez",
    "dois": "devez",
    "vois": "voyez",
    "crois": "croyez",
    "tiens": "tenez",
    "viens": "venez",
    "prends": "prenez",
    "mets": "mettez",
    "connais": "connaissez",
    "comprends": "comprenez",
    "écris": "écrivez",
    "lis": "lisez",
    "vis": "vivez",
    "cours": "courez",
    "pars": "partez",
    "sors": "sortez",
    "dors": "dormez",
    "sers": "servez",
    "sois": "soyez",
    "aies": "ayez",
}
_VOUS_2SG_RE = re.compile(
    r"\b(vous)\s+(?:(ne|en|y|le|la|les)\s+)?(" + "|".join(_VOUS_2SG_FIXES) + r")\b",
    flags=re.IGNORECASE,
)
_PRECEDING_SUBJECT_WORDS = frozenset(
    {"je", "tu", "il", "elle", "on", "ils", "elles", "nous", "qui", "me", "te"}
)

_SE_INF_RE = re.compile(
    r"\b(qui|il|elle|on|ils|elles)\s+(?:(ne)\s+)?(se|s['’])\s*([a-zà-öø-ÿ]{2,}(?:er|ir|re|oir)|voir|dire|lire|rire|unir|fuir)\b",
    flags=re.IGNORECASE,
)
_SE_INF_NON_ER_FIXES: dict[str, tuple[str, str]] = {
    # -ir verbs: infinitive -> (3sg, 3pl)
    "sentir": ("sent", "sentent"),
    "tenir": ("tient", "tiennent"),
    "souvenir": ("souvient", "souviennent"),
    "revenir": ("revient", "reviennent"),
    "devenir": ("devient", "deviennent"),
    "maintenir": ("maintient", "maintiennent"),
    "retenir": ("retient", "retiennent"),
    "soutenir": ("soutient", "soutiennent"),
    "abstenir": ("abstient", "abstiennent"),
    "servir": ("sert", "servent"),
    "fuir": ("fuit", "fuient"),
    "réunir": ("réunit", "réunissent"),
    "évanouir": ("évanouit", "évanouissent"),
    "saisir": ("saisit", "saisissent"),
    "ouvrir": ("ouvre", "ouvrent"),
    "découvrir": ("découvre", "découvrent"),
    "endormir": ("endort", "endorment"),
    "assoupir": ("assoupit", "assoupissent"),
    "enrichir": ("enrichit", "enrichissent"),
    "appauvrir": ("appauvrit", "appauvrissent"),
    "réjouir": ("réjouit", "réjouissent"),
    "convertir": ("convertit", "convertissent"),
    "unir": ("unit", "unissent"),
    "mourir": ("meurt", "meurent"),
    "courir": ("court", "courent"),
    "repentir": ("repent", "repentent"),
    "blottir": ("blottit", "blottissent"),
    "tapir": ("tapit", "tapissent"),
    "épanouir": ("épanouit", "épanouissent"),
    "divertir": ("divertit", "divertissent"),
    # -re verbs
    "rendre": ("rend", "rendent"),
    "taire": ("tait", "taisent"),
    "battre": ("bat", "battent"),
    "défendre": ("défend", "défendent"),
    "plaindre": ("plaint", "plaignent"),
    "perdre": ("perd", "perdent"),
    "remettre": ("remet", "remettent"),
    "soumettre": ("soumet", "soumettent"),
    "compromettre": ("compromet", "compromettent"),
    "mettre": ("met", "mettent"),
    "inscrire": ("inscrit", "inscrivent"),
    "décrire": ("décrit", "décrivent"),
    "écrire": ("écrit", "écrivent"),
    "entendre": ("entend", "entendent"),
    "détendre": ("détend", "détendent"),
    "étendre": ("étend", "étendent"),
    "attendre": ("attend", "attendent"),
    "comprendre": ("comprend", "comprennent"),
    "prendre": ("prend", "prennent"),
    "apprendre": ("apprend", "apprennent"),
    "confondre": ("confond", "confondent"),
    "répondre": ("répond", "répondent"),
    "conduire": ("conduit", "conduisent"),
    "produire": ("produit", "produisent"),
    "traduire": ("traduit", "traduisent"),
    "réduire": ("réduit", "réduisent"),
    "détruire": ("détruit", "détruisent"),
    "construire": ("construit", "construisent"),
    "croire": ("croit", "croient"),
    "rire": ("rit", "rient"),
    "suffire": ("suffit", "suffisent"),
    "suivre": ("suit", "suivent"),
    "poursuivre": ("poursuit", "poursuivent"),
    "résoudre": ("résout", "résolvent"),
    "dissoudre": ("dissout", "dissolvent"),
    "naître": ("naît", "naissent"),
    "connaître": ("connaît", "connaissent"),
    "reconnaître": ("reconnaît", "reconnaissent"),
    "nuire": ("nuit", "nuisent"),
    "dire": ("dit", "disent"),
    "lire": ("lit", "lisent"),
    "vendre": ("vend", "vendent"),
    "joindre": ("joint", "joignent"),
    "rejoindre": ("rejoint", "rejoignent"),
    "craindre": ("craint", "craignent"),
    "contraindre": ("contraint", "contraignent"),
    "éteindre": ("éteint", "éteignent"),
    "atteindre": ("atteint", "atteignent"),
    # -oir verbs
    "voir": ("voit", "voient"),
    "revoir": ("revoit", "revoient"),
    "apercevoir": ("aperçoit", "aperçoivent"),
    "concevoir": ("conçoit", "conçoivent"),
    "recevoir": ("reçoit", "reçoivent"),
    "décevoir": ("déçoit", "déçoivent"),
    "asseoir": ("assied", "asseyent"),
    "savoir": ("sait", "savent"),
    "devoir": ("doit", "doivent"),
    "pouvoir": ("peut", "peuvent"),
    "vouloir": ("veut", "veulent"),
    "mouvoir": ("meut", "meuvent"),
    "émouvoir": ("émeut", "émeuvent"),
}
_NON_VERB_ER_WORDS = frozenset(
    {
        "cher", "léger", "amer", "entier", "dernier", "premier", "fier", "hiver",
        "super", "inter", "hyper", "leader", "cluster", "server", "scanner",
        "dîner", "déjeuner", "souper", "goûter", "cahier", "papier", "acier",
        "quartier", "escalier", "panier", "courrier", "dossier", "fichier",
        "métier", "chantier", "sentier", "rocher", "clocher", "plancher",
        "berger", "verger", "danger", "étranger", "passager", "messager",
    }
)

# 5c. Short-window subject-verb agreement (Ticket 15).
# Unambiguous finite-verb mismatches per subject pronoun group.
_SV_PRON_FIXES: dict[str, dict[str, str]] = {
    "je": {
        "es": "suis", "est": "suis", "sommes": "suis", "êtes": "suis", "sont": "suis",
        "as": "ai", "a": "ai", "avons": "ai", "avez": "ai", "ont": "ai",
        "vas": "vais", "va": "vais", "allons": "vais", "allez": "vais", "vont": "vais",
        "font": "fais", "faites": "fais", "faisons": "fais",
        "peut": "peux", "pouvons": "peux", "pouvez": "peux", "peuvent": "peux",
        "veut": "veux", "voulons": "veux", "voulez": "veux", "veulent": "veux",
        "doit": "dois", "devons": "dois", "devez": "dois", "doivent": "dois",
        "sait": "sais", "savons": "sais", "savez": "sais", "savent": "sais",
        "vient": "viens", "venons": "viens", "venez": "viens", "viennent": "viens",
        "tient": "tiens", "tenons": "tiens", "tenez": "tiens", "tiennent": "tiens",
        "prend": "prends", "met": "mets",
    },
    "tu": {
        "suis": "es", "est": "es", "sommes": "es", "êtes": "es", "sont": "es",
        "ai": "as", "a": "as", "avons": "as", "avez": "as", "ont": "as",
        "vais": "vas", "va": "vas", "allons": "vas", "allez": "vas", "vont": "vas",
        "font": "fais", "faites": "fais", "faisons": "fais",
        "peut": "peux", "pouvons": "peux", "pouvez": "peux", "peuvent": "peux",
        "veut": "veux", "voulons": "veux", "voulez": "veux", "veulent": "veux",
        "doit": "dois", "devons": "dois", "devez": "dois", "doivent": "dois",
        "sait": "sais", "savons": "sais", "savez": "sais", "savent": "sais",
        "vient": "viens", "venons": "viens", "venez": "viens", "viennent": "viens",
        "tient": "tiens", "tenons": "tiens", "tenez": "tiens", "tiennent": "tiens",
        "prend": "prends", "met": "mets",
    },
    "3sg": {
        "suis": "est", "es": "est", "sommes": "est", "êtes": "est", "sont": "est",
        "ai": "a", "as": "a", "avons": "a", "avez": "a", "ont": "a",
        "vais": "va", "vas": "va", "allons": "va", "allez": "va", "vont": "va",
        "fais": "fait", "faisons": "fait", "faites": "fait", "font": "fait",
        "peux": "peut", "pouvons": "peut", "pouvez": "peut", "peuvent": "peut",
        "veux": "veut", "voulons": "veut", "voulez": "veut", "veulent": "veut",
        "dois": "doit", "devons": "doit", "devez": "doit", "doivent": "doit",
        "sais": "sait", "savons": "sait", "savez": "sait", "savent": "sait",
        "viens": "vient", "venons": "vient", "venez": "vient", "viennent": "vient",
        "tiens": "tient", "tenons": "tient", "tenez": "tient", "tiennent": "tient",
        "prends": "prend", "mets": "met", "dis": "dit", "vois": "voit", "crois": "croit",
    },
    "nous": {
        "suis": "sommes", "es": "sommes", "est": "sommes", "êtes": "sommes", "sont": "sommes",
        "ai": "avons", "as": "avons", "a": "avons", "avez": "avons", "ont": "avons",
        "vais": "allons", "vas": "allons", "va": "allons", "allez": "allons", "vont": "allons",
        "fais": "faisons", "fait": "faisons", "faites": "faisons", "font": "faisons",
        "peux": "pouvons", "peut": "pouvons", "pouvez": "pouvons", "peuvent": "pouvons",
        "veux": "voulons", "veut": "voulons", "voulez": "voulons", "veulent": "voulons",
        "dois": "devons", "doit": "devons", "devez": "devons", "doivent": "devons",
        "sais": "savons", "sait": "savons", "savez": "savons", "savent": "savons",
        "viens": "venons", "vient": "venons", "venez": "venons", "viennent": "venons",
    },
    "3pl": {
        "suis": "sont", "es": "sont", "est": "sont", "sommes": "sont", "êtes": "sont",
        "ai": "ont", "as": "ont", "a": "ont", "avons": "ont", "avez": "ont",
        "vais": "vont", "vas": "vont", "va": "vont", "allons": "vont", "allez": "vont",
        "fais": "font", "fait": "font", "faisons": "font", "faites": "font",
        "peux": "peuvent", "peut": "peuvent", "pouvons": "peuvent", "pouvez": "peuvent",
        "veux": "veulent", "veut": "veulent", "voulons": "veulent", "voulez": "veulent",
        "dois": "doivent", "doit": "doivent", "devons": "doivent", "devez": "doivent",
        "sais": "savent", "sait": "savent", "savons": "savent", "savez": "savent",
        "viens": "viennent", "vient": "viennent", "venons": "viennent", "venez": "viennent",
    },
}
_SV_PRON_VERB_RE = re.compile(
    r"\b(je|tu|il|elle|on|nous|ils|elles)\s+"
    r"(?:(?:ne|n['’]|se|s['’]|me|m['’]|te|t['’]|le|la|les|lui|leur|en|y)\s*){0,2}"
    r"([a-zà-öø-ÿ]{1,20})\b",
    flags=re.IGNORECASE,
)
# Words/punctuation allowed immediately before `nous` when `nous` acts as a true subject.
_NOUS_SUBJECT_LEAD_WORDS = frozenset(
    {
        "que", "qu'", "qu’", "et", "ou", "mais", "donc", "car", "ni", "si", "or",
        "quand", "lorsque", "lorsqu'", "lorsqu’", "puisque", "puisqu'", "puisqu’",
        "comme", "alors", "ainsi", "puis", "ensuite", "cependant", "toutefois", "pourtant",
    }
)
_SV_NOMINAL_AUX_RE = re.compile(
    r"\b(aucun|aucune|chaque|nul|nulle|ce|cet|cette|le|la|l['’]|un|une)\s+"
    r"([a-zà-öø-ÿ]{2,})\s+"
    r"(?:(ne|n['’])\s*)?"
    r"(ont|sont)\b",
    flags=re.IGNORECASE,
)
_SV_PREP_BEFORE_NOMINAL = frozenset(
    {
        "de", "d'", "d’", "à", "en", "dans", "par", "pour", "sur", "sous", "avec",
        "sans", "chez", "vers", "entre", "contre", "devant", "derrière", "avant",
        "après", "selon", "malgré", "depuis", "pendant", "parmi", "hors", "via", "dont",
    }
)
_SV_COLLECTIVE_NOUNS = frozenset(
    {
        "plupart", "majorité", "minorité", "moitié", "foule", "dizaine", "centaine",
        "millier", "masse", "série", "partie", "totalité", "multitude", "poignée",
        "bande", "quantité", "nombre", "bon", "grand",
    }
)
_SV_AUX_SING_MAP = {"ont": "a", "sont": "est"}

# Bare past participle after clitic without auxiliary (e.g. `ou lui soumis`, `il lui donné`).
_ORPHAN_PP_WORDS = (
    "soumis|promis|remis|transmis|permis|admis|omis|compris|appris|pris|"
    "donné|envoyé|reçu|rendu|vendu|ouvert|couvert|offert|souffert|"
    "connu|reconnu|entendu|attendu|répondu|perdu|défendu"
)
_ORPHAN_PP_WORDS_SET = frozenset(_ORPHAN_PP_WORDS.split("|"))
_ORPHAN_PP_COORD_RE = re.compile(
    r"(?:^|[\s,;:])(ou|et|ni)\s+(lui|leur)\s+(" + _ORPHAN_PP_WORDS + r")\b",
    flags=re.IGNORECASE,
)
_ORPHAN_PP_SUBJ_RE = re.compile(
    r"\b(il|elle|on|ils|elles|je|tu|nous)\s+(lui|leur|nous|vous|me|te)\s+("
    + _ORPHAN_PP_WORDS
    + r"|[a-zà-öø-ÿ]{3,}ée?s?)\b",
    flags=re.IGNORECASE,
)
_ORPHAN_PP_PASSIVE_FOLLOW_RE = re.compile(r"^\s+(?:à|au|aux|par|pour|en)\b", flags=re.IGNORECASE)

# 5d. Explicit subjunctive triggers (Ticket 17; `après que` intentionally excluded).
_SUBJ_TRIGGER_RE = re.compile(
    r"\b((?:il\s+(?:faut|faudra|faudrait|fallait)|faut|bien|pour|afin|avant|sans)\s+qu(?:e\s+|['’])|"
    r"quoiqu(?:e\s+|['’]))"
    r"(ils|elles|je|j['’]|tu|il|elle|on|nous|vous)\s*"
    r"(?:(?:ne|n['’]|se|s['’]|me|m['’]|te|t['’]|le|la|les|lui|leur|en|y)\s*){0,2}"
    r"([a-zà-öø-ÿ]{1,20})\b",
    flags=re.IGNORECASE,
)
_SUBJ_IND_TO_SUBJ: dict[str, dict[str, str]] = {
    "je": {
        "suis": "sois", "ai": "aie", "vais": "aille", "fais": "fasse", "peux": "puisse",
        "sais": "sache", "veux": "veuille", "viens": "vienne", "tiens": "tienne",
        "dois": "doive", "prends": "prenne", "bois": "boive", "vois": "voie",
        "crois": "croie", "dis": "dise", "lis": "lise", "écris": "écrive",
        "mets": "mette", "pars": "parte", "sors": "sorte", "connais": "connaisse",
        "reçois": "reçoive", "vaux": "vaille", "finis": "finisse", "choisis": "choisisse",
        "réussis": "réussisse", "agis": "agisse",
    },
    "tu": {
        "es": "sois", "as": "aies", "vas": "ailles", "fais": "fasses", "peux": "puisses",
        "sais": "saches", "veux": "veuilles", "viens": "viennes", "tiens": "tiennes",
        "dois": "doives", "prends": "prennes", "bois": "boives", "vois": "voies",
        "crois": "croies", "dis": "dises", "lis": "lises", "écris": "écrives",
        "mets": "mettes", "pars": "partes", "sors": "sortes", "connais": "connaisses",
        "reçois": "reçoives", "vaux": "vailles", "finis": "finisses", "choisis": "choisisses",
        "réussis": "réussisses", "agis": "agisses",
    },
    "3sg": {
        "est": "soit", "a": "ait", "va": "aille", "fait": "fasse", "peut": "puisse",
        "sait": "sache", "veut": "veuille", "vient": "vienne", "viens": "vienne",
        "tient": "tienne", "tiens": "tienne", "doit": "doive", "dois": "doive",
        "prend": "prenne", "prends": "prenne", "boit": "boive", "bois": "boive",
        "voit": "voie", "vois": "voie", "croit": "croie", "crois": "croie",
        "dit": "dise", "dis": "dise", "lit": "lise", "lis": "lise",
        "écrit": "écrive", "écris": "écrive", "met": "mette", "mets": "mette",
        "part": "parte", "pars": "parte", "sort": "sorte", "sors": "sorte",
        "connaît": "connaisse", "connait": "connaisse", "reçoit": "reçoive", "recoit": "reçoive",
        "vaut": "vaille", "faut": "faille", "finit": "finisse", "choisit": "choisisse",
        "réussit": "réussisse", "agit": "agisse",
        "suis": "soit", "es": "soit", "ai": "ait", "as": "ait", "vais": "aille", "vas": "aille",
        "fais": "fasse", "peux": "puisse", "sais": "sache", "veux": "veuille",
    },
    "3pl": {
        "sont": "soient", "ont": "aient", "vont": "aillent", "font": "fassent",
        "peuvent": "puissent", "savent": "sachent", "veulent": "veuillent",
    },
    "nous": {
        "sommes": "soyons", "avons": "ayons", "allons": "allions", "faisons": "fassions",
        "pouvons": "puissions", "savons": "sachions", "voulons": "voulions",
    },
    "vous": {
        "êtes": "soyez", "avez": "ayez", "allez": "alliez", "faites": "fassiez",
        "pouvez": "puissiez", "savez": "sachiez", "voulez": "vouliez",
    },
}

# 12. Balanced delimiters & broken Markdown emphasis punctuation (Ticket 19).
_PARA_SPAN_RE = re.compile(r"(?:[^\n]|\n(?!\s*\n))+")
_INLINE_CODE_SPAN_RE = re.compile(r"```.*?```|`[^`\n]*`", flags=re.DOTALL)
_LIST_MARKER_CLOSE_PAREN_RE = re.compile(
    r"(?:^|[\n\r])[ \t]*(?:\d{1,3}|[a-zA-Z]|[ivxlcdmIVXLCDM]{1,4})$"
)
_MD_PUNCT_STAR_RE = re.compile(r"(?<!\*)([»”\"]?[.!?;:,…]|[»”\"])([ \t]+)(\*(?!\*|\s))([A-Za-zÀ-ÖØ-öø-ÿŒœÆæ])")

# 8. Multi-token hyphenations, lexical inversions, `fr-FR` numeric regionalisms, and pleonasms (Ticket 13).
_MULTITOKEN_HYPHEN_MAP: dict[str, str] = {
    "back office": "back-office",
    "front office": "front-office",
    "vis à vis": "vis-à-vis",
    "hors la loi": "hors-la-loi",
    "soi disant": "soi-disant",
    "soit disant": "soi-disant",
    "week end": "week-end",
    "week ends": "week-ends",
    "avant hier": "avant-hier",
    "après demain": "après-demain",
    "au dessus": "au-dessus",
    "au dessous": "au-dessous",
    "au delà": "au-delà",
    "par dessus": "par-dessus",
    "par dessous": "par-dessous",
    "là bas": "là-bas",
    "là haut": "là-haut",
    "là dedans": "là-dedans",
    "là dessus": "là-dessus",
    "là dessous": "là-dessous",
    "ci joint": "ci-joint",
    "ci dessus": "ci-dessus",
    "ci dessous": "ci-dessous",
    "ci après": "ci-après",
    "ci contre": "ci-contre",
    "ci inclus": "ci-inclus",
    "c'est à dire": "c'est-à-dire",
    "rendez vous": "rendez-vous",
    "chef d'œuvre": "chef-d'œuvre",
    "sous traitant": "sous-traitant",
    "sous traitance": "sous-traitance",
    "sous sol": "sous-sol",
    "sous sols": "sous-sols",
    "sous titre": "sous-titre",
    "sous titres": "sous-titres",
    "non lieu": "non-lieu",
    "non violence": "non-violence",
    "arc en ciel": "arc-en-ciel",
    "porte parole": "porte-parole",
    "sans abri": "sans-abri",
    "entre temps": "entre-temps",
    "quasi totalité": "quasi-totalité",
    "demi heure": "demi-heure",
    "demi heures": "demi-heures",
    "arrière plan": "arrière-plan",
}
_MULTITOKEN_HYPHEN_RE = re.compile(
    r"(?<![\w'-])("
    + "|".join(
        re.escape(k).replace(r"\ ", r"\s+").replace("'", r"['’]")
        for k in sorted(_MULTITOKEN_HYPHEN_MAP, key=len, reverse=True)
    )
    + r")(?![\w'-])",
    flags=re.IGNORECASE,
)

_RENDU_COMPTE_RE = re.compile(r"\b(rendu)([\s-]+)(compte)(s?)\b|\b(rendus)([\s-]+)(comptes)\b", flags=re.IGNORECASE)
_AUX_AVOIR_ETRE = frozenset(
    {
        "ai", "as", "a", "avons", "avez", "ont", "avais", "avait", "avions", "aviez", "avaient",
        "eus", "eut", "eûmes", "eûtes", "eurent", "aurai", "auras", "aura", "aurons", "aurez", "auront",
        "aurais", "aurait", "aurions", "auriez", "auraient", "aie", "aies", "ait", "ayons", "ayez", "aient",
        "avoir", "ayant",
        "suis", "es", "est", "sommes", "êtes", "sont", "étais", "était", "étions", "étiez", "étaient",
        "fus", "fut", "fûmes", "fûtes", "furent", "serai", "seras", "sera", "serons", "serez", "seront",
        "serais", "serait", "serions", "seriez", "seraient", "sois", "soit", "soyons", "soyez", "soient",
        "être", "étant",
    }
)
_RENDU_SKIP_WORDS = frozenset(
    {
        "pas", "plus", "jamais", "rien", "guère", "déjà", "bien", "mal", "mieux", "en", "y",
        "enfin", "toujours", "encore", "exactement", "immédiatement", "vite", "pleinement",
        "clairement", "totalement", "rapidement", "vraiment", "même", "point",
    }
)

_REGIONALISM_NUM_MAP: dict[str, str] = {
    "septante": "soixante-dix",
    "octante": "quatre-vingts",
    "huitante": "quatre-vingts",
    "nonante": "quatre-vingt-dix",
}
_REGIONALISM_NUM_RE = re.compile(
    r"(?<![\w'-])(septante|octante|huitante|nonante)(?![\w'-])",
    flags=re.IGNORECASE,
)

_PLEONASM_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(voire)\s+m[êe]me\b", flags=re.IGNORECASE), r"\1"),
    (re.compile(r"\bau\s+jour\s+d['’](aujourd['’]hui)\b", flags=re.IGNORECASE), r"\1"),
    (
        re.compile(
            r"\bmalgr[éè]\s+que\b(?!\s*(?:j['’]en\s+aie|tu\s+en\s+aies|il\s+en\s+ait|elle\s+en\s+ait|"
            r"on\s+en\s+ait|nous\s+en\s+ayons|vous\s+en\s+ayez|ils\s+en\s+aient|elles\s+en\s+aient)\b)",
            flags=re.IGNORECASE,
        ),
        "bien que",
    ),
    (
        re.compile(
            r"\b(monter|monte|montes|montons|montez|montent|montait|montaient|mont[ée]e?s?|montera|monteront|monta|mont[èe]rent)\s+en\s+haut\b",
            flags=re.IGNORECASE,
        ),
        r"\1",
    ),
    (
        re.compile(
            r"\b(descendre|descend|descends|descendons|descendez|descendent|descendait|descendaient|descendue?s?|descendra|descendront|descendit|descendirent)\s+en\s+bas\b",
            flags=re.IGNORECASE,
        ),
        r"\1",
    ),
    (
        re.compile(r"\bau\s+final\b(?!\s+(?:de\b|d['’]|du\b|des\b))", flags=re.IGNORECASE),
        "finalement",
    ),
)

# 9. Institutional conventions (`fr-FR` administrative typography, Ticket 14).
_MINISTERE_DOMAINS = (
    "affaires étrangères",
    "agriculture",
    "aménagement du territoire",
    "armées",
    "budget",
    "cohésion des territoires",
    "comptes publics",
    "culture",
    "défense",
    "économie",
    "éducation nationale",
    "enseignement supérieur",
    "environnement",
    "finances",
    "fonction publique",
    "industrie",
    "intérieur",
    "jeunesse",
    "justice",
    "logement",
    "mer",
    "outre-mer",
    "recherche",
    "santé",
    "solidarités?",
    "sports?",
    "transition écologique",
    "transports?",
    "travail",
    "ville",
)
_MINISTERE_DOMAIN_RE = re.compile(
    r"\b(minist[èe]re\s+(?:de\s+l['’]|de\s+la\s+|du\s+|des\s+))("
    + "|".join(_MINISTERE_DOMAINS)
    + r")\b",
    flags=re.IGNORECASE,
)

_FR_MONTHS = (
    "janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre"
)
_D_ICI_TEMP_RE = re.compile(
    rf"\b(d['’]ici)\s+((?:19|20|21)\d{{2}}|{_FR_MONTHS})\b",
    flags=re.IGNORECASE,
)

# 10. Core homophones and `-é`/`-er` confusion (Ticket 16).
_A_LOCUTION_RE = re.compile(
    r"\b(a)\s+(peine|nouveau|présent|propos|travers|côté|cause|jamais|vrai|droite|gauche|midi|minuit|bientôt|demain|hier)\b",
    flags=re.IGNORECASE,
)
_A_SUBJECT_PREV = frozenset(
    {
        "il", "elle", "on", "qui", "qu'", "ce", "c'", "cela", "ça", "ceci",
        "chacun", "personne", "rien", "tout", "aucun", "ne", "n'", "y",
    }
)
_A_PREP_TRIGGER_RE = re.compile(
    r"\b(gr[âa]ce|quant|face|suite|conform[ée]ment|contrairement|par\s+rapport|vis-à-vis|jusqu['’])\s*(a)\b(?=\s+(?:la|le|les|l['’]|ce|cet|cette|ces|mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leur|leurs|un|une|des|lui|elle|eux|nous|vous|toi|moi)\b)",
    flags=re.IGNORECASE,
)
_A_INF_TRIGGER_RE = re.compile(
    r"\b(pr[êe]te?s?|difficile|facile|impossible|utile|inutile|simple|rien|reste|restent|tend|tendent|vise|visent|cherche|cherchent|commence|commencent|continue|continuent|parvient|parviennent|apprend|apprennent|aide|aident|invite|invitent|pense|pensent|songe|songent|h[ée]site|h[ée]sitent|renonce|renoncent|sert|servent|consiste|consistaient|s['’]engage|s['’]engagent)\s+(a)\s+([a-zà-öø-ÿ]{3,}(?:er|ir|re|oir))\b",
    flags=re.IGNORECASE,
)
_SPURIOUS_A_GRAVE_RE = re.compile(
    r"\b(il\s+y|il|elle|on|qui|cela|ça|ceci|chacun|personne)\s+(à)\b",
    flags=re.IGNORECASE,
)
_OU_TO_GRAVE_RE = re.compile(
    r"\b(l[àa]|d['’]|par|jusqu['’]|partout|"
    r"(?:le|au|du)\s+moment|dans\s+le\s+cas|le\s+jour|l['’]ann[ée]e|l['’]heure|"
    r"la\s+ville|le\s+pays|le\s+lieu|l['’]endroit|la\s+salle|le\s+bureau|"
    r"la\s+maison|la\s+rue|le\s+village|le\s+quartier|la\s+r[ée]gion|le\s+monde|"
    r"la\s+p[ée]riode|l['’][ée]poque)\s+(ou)\b",
    flags=re.IGNORECASE,
)
_OU_GRAVE_TO_OU_RE = re.compile(
    r"\b(où)\s+(bien)\b|"
    r"\b(plus|moins|t[ôo]t|tard|oui|non|vrai|faux|ici|l[àa]-bas)\s+(où)\s+(moins|plus|tard|t[ôo]t|non|oui|faux|vrai|ailleurs)\b",
    flags=re.IGNORECASE,
)
_CE_TO_SE_RE = re.compile(
    r"\b(il|elle|on|ils|elles|qui)\s+(?:(ne)\s+)?(ce)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_SE_TO_CE_FIXED_RE = re.compile(
    r"\b(se)\s+(qui|que|dont|qu['’]|soir|matin|jour|mois|temps|moment|point|cas|type|genre|projet|sujet|probl[èe]me|travail|dossier|texte|livre|rapport|plan|lieu|pays|monde)\b",
    flags=re.IGNORECASE,
)
_SE_AFTER_PREP_RE = re.compile(
    r"\b(dans|sur|pour|par|avec|sans|chez|apr[èe]s|avant|depuis|pendant|malgr[ée]|selon|vers|contre|entre|devant|derri[èe]re|sous|en|est|sont|serait|c['’]est|c['’][ée]tait)\s+(se)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_SON_TO_SONT_RE = re.compile(
    r"\b(?:(ils|elles)\s+(?:(?:ne|se|en|y)\s+)?|(se|s['’])\s*)(son)\b|\b(ne|n['’])\s*(son)\s+(pas|plus|jamais|point|gu[èe]re)\b",
    flags=re.IGNORECASE,
)
_SONT_TO_SON_RE = re.compile(
    r"\b(de|d['’]|à|au|du|en|dans|sur|pour|par|avec|sans|chez|avant|apr[èe]s|depuis|pendant|vers|contre|sous|malgr[ée]|selon)\s+(sont)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_ON_TO_ONT_RE = re.compile(
    r"\b(ils|elles)\s+(?:(?:ne|en|y|le|la|les|lui|leur|se)\s+)?(on)\b|\b(n['’])\s*(on)\s+(pas|plus|jamais|rien|point|gu[èe]re)\b",
    flags=re.IGNORECASE,
)
_ONT_TO_ON_RE = re.compile(
    r"\b(ont)\s+(a|va|est|peut|doit|veut|sait|voit|croit|met|prend|vient|tient|part|sort|dort|vit|lit|conna[îi]t|comprend|ne|n['’]|se|s['’])\b",
    flags=re.IGNORECASE,
)
_ET_TO_EST_RE = re.compile(
    r"\b(c['’]|n['’])\s*(et)\b|\b(il|elle|on|qui|cela|ça|ceci)\s+(et)\s+(un|une|le|la|les|pas|plus|tr[èe]s|trop|bien|mal|d[ée]j[àa]|encore|en|à|de|possible|impossible|vrai|faux|n[ée]cessaire|important|indispensable|temps|clair|[ée]vident)\b",
    flags=re.IGNORECASE,
)
_EST_TO_ET_RE = re.compile(
    r"\b(moi|toi|lui|eux|elles|nous|vous)\s+(est)\s+(moi|toi|lui|elle|eux|elles|nous|vous)\b|"
    r"\b(jour|matin|p[èe]re|homme|noir|ici|un)\s+(est)\s+(nuit|soir|m[èe]re|femme|blanc|l[àa]|deux)\b",
    flags=re.IGNORECASE,
)
_CES_TO_SES_RE = re.compile(
    r"\b(à|de|dans)\s+(ces)\s+(c[ôo]t[ée]s|d[ée]pens|risques\s+et\s+p[ée]rils|propres\s+(?:yeux|mains|mots|termes|int[ée]r[êe]ts))\b",
    flags=re.IGNORECASE,
)
_SES_TO_CES_RE = re.compile(
    r"\b(ses)\s+([a-zà-öø-ÿ]+(?:-l[àa]|-ci))\b",
    flags=re.IGNORECASE,
)
_SA_TO_CA_RE = re.compile(
    r"\b(sa)\s+(n['’]|ne|va|fait|faisait|fera|se|peut|pouvait|doit|devait|veut|voulait|suffit|para[îi]t|semble|reste|marche|fonctionne|arrive|vient|commence|continue|d[ée]pend|change|passe|est|[ée]tait|sera|serait|a|avait|aura|aurait)\b",
    flags=re.IGNORECASE,
)
_CA_TO_SA_RE = re.compile(
    r"\b(ça)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_LEUR_TO_LEURS_RE = re.compile(
    r"\b(leur)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_LEURS_TO_LEUR_RE = re.compile(
    r"\b(il|elle|on|ils|elles|je|tu|nous|vous|qui|ne|n['’]|se|s['’]|va|vont|vais|peut|peuvent|doit|doivent|veut|veulent|faut|pour)\s+(leurs)\s+([a-zà-öø-ÿ]+)\b",
    flags=re.IGNORECASE,
)
_PEUT_ETRE_TO_VERB_RE = re.compile(
    r"\b(il|elle|on|cela|ça|ceci|qui|ne|n['’])\s+(peut-être)\b",
    flags=re.IGNORECASE,
)
_PEUT_VERB_TO_ADV_RE = re.compile(
    r"(?:^|[.!?…]\s+|\n+|[,;]\s+)(peut\s+[êe]tre)\s+(que|qu['’]|bien|,)|"
    r"\b(est|[ée]tait|sera|serait|sont|[ée]taient|a|avait|aura|aurait|ont|viendra|viendront|ira|iront|fera|feront|arrivera|arriveront|pourrait|pourraient|ou)\s+(peut\s+[êe]tre)\b",
    flags=re.IGNORECASE,
)
_PLUTOT_TO_PLUS_TOT_RE = re.compile(
    r"\b(un\s+peu|beaucoup|nettement|sensiblement|l[ée]g[èe]rement|au|le)\s+(plut[ôo]t)\b|"
    r"\b(plut[ôo]t)\s+(que\s+pr[ée]vu|qu['’]avant|qu['’]hier|dans\s+la\s+(?:journ[ée]e|matin[ée]e|soir[ée]e|semaine|saison)|ce\s+(?:matin|soir)|la\s+veille|possible)\b",
    flags=re.IGNORECASE,
)
_PLUS_TOT_TO_PLUTOT_RE = re.compile(
    r"\b(plus\s+t[ôo]t)\s+(que\s+de\s+[a-zà-öø-ÿ]+(?:er|ir|re|oir))\b|"
    r"\b(est|[ée]tait|sera|serait|semble|para[îi]t|reste|trouve|pr[ée]f[èe]re|pr[ée]f[èe]rent|choisit|choisissent|opte|optent|optait)\s+(plus\s+t[ôo]t)\s+(favorable|d[ée]favorable|positif|n[ée]gatif|bon|bonne|mauvais|mauvaise|simple|complexe|difficile|facile|long|longue|court|courte|rare|fr[ée]quent|int[ée]ressant|calme|rapide|lent|grand|grande|petit|petite|vrai|faux)\b",
    flags=re.IGNORECASE,
)
_QUELQUE_TO_QUEL_QUE_RE = re.compile(
    r"\b(quelque)\s+(soit|soient|f[ûu]t|fussent)\b",
    flags=re.IGNORECASE,
)
_QUEL_QUE_TO_QUELQUE_RE = re.compile(
    r"\b(quel\s+que)\s+(chose|part|temps|fois|peu|un|une|uns|unes|\d+|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|vingt|trente|quarante|cinquante|soixante|cent|mille)\b",
    flags=re.IGNORECASE,
)
_ER_WORD_RE = re.compile(r"\b([a-zà-öø-ÿ]{3,}er)\b", flags=re.IGNORECASE)
_PREP_PP_RE = re.compile(
    r"\b(à|de|pour|sans)\s+([a-zà-öø-ÿ]{3,}é)\b",
    flags=re.IGNORECASE,
)
_DE_QUANT_PREV = frozenset(
    {
        "beaucoup", "peu", "plus", "moins", "trop", "assez", "tant", "autant",
        "pas", "jamais", "rien", "personne", "quoi", "chose", "ceci", "cela", "ça",
    }
)
_QUOTED_SEG_RE = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')
_VOCATIVE_HONORIFIC_RE = re.compile(
    r"(?:^|\n+|[,;]\s*)\s*(?:Madame|Monsieur|Mademoiselle|Mesdames|Messieurs|Maître)"
    r"(?:\s+(?:la|le|l['’]|les|de\s+la|du|des)\s+[A-ZÀ-ÖØ-ÞŒÆ][A-Za-zÀ-ÖØ-öø-ÿŒœÆæ'-]*)?"
    r"\s*,",
)
_VOUS_MARKER_RE = re.compile(
    r"(?<!rendez-)\b(?:vous-mêmes?|vous|votre|vos|veuillez)\b",
    flags=re.IGNORECASE,
)
_TU_MARKER_RE = re.compile(
    r"\b(?:toi-même|tu|te|toi|ton|ta|tes)\b|\bt['’](?=[a-zà-öø-ÿœæ])",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class MorphTraits:
    """Compact morphological summary shared across agreement/verb rules."""

    tags: frozenset[str]
    pos: frozenset[str]
    noun_genders: frozenset[str]
    noun_numbers: frozenset[str]
    adj_genders: frozenset[str]
    adj_numbers: frozenset[str]
    is_verb: bool
    is_adverb: bool
    is_invariable_number: bool


_EMPTY_TRAITS = MorphTraits(
    tags=frozenset(),
    pos=frozenset(),
    noun_genders=frozenset(),
    noun_numbers=frozenset(),
    adj_genders=frozenset(),
    adj_numbers=frozenset(),
    is_verb=False,
    is_adverb=False,
    is_invariable_number=False,
)


def _lookup_morph_tags(
    word_l: str,
    morph: dict[str, frozenset[str]],
    *,
    allow_prefix_fallback: bool = True,
) -> frozenset[str]:
    tags = morph.get(word_l)
    if tags:
        return tags
    if allow_prefix_fallback and "-" in word_l:
        head, tail = word_l.rsplit("-", 1)
        if len(head) >= 2 and len(tail) >= 4:
            return morph.get(tail, frozenset())
    return frozenset()


def morph_traits(
    word: str,
    morph: dict[str, frozenset[str]] | None,
    *,
    allow_prefix_fallback: bool = True,
) -> MorphTraits:
    """Return normalized morphological traits for `word` (shared by Tickets 12/15/17)."""
    if not morph or not word:
        return _EMPTY_TRAITS
    wl = word.lower().replace("’", "'")
    tags = _lookup_morph_tags(wl, morph, allow_prefix_fallback=allow_prefix_fallback)
    if not tags:
        return _EMPTY_TRAITS
    pos = frozenset(t[0] for t in tags if t)
    noun_tags = [t for t in tags if t.startswith("N") and len(t) == 3]
    adj_tags = [t for t in tags if t.startswith("A") and len(t) == 3]
    noun_g = frozenset(t[1] for t in noun_tags if t[1] in ("m", "f", "?"))
    noun_n = frozenset(t[2] for t in noun_tags if t[2] in ("s", "p", "?"))
    adj_g = frozenset(t[1] for t in adj_tags if t[1] in ("m", "f", "?"))
    adj_n = frozenset(t[2] for t in adj_tags if t[2] in ("s", "p", "?"))
    return MorphTraits(
        tags=tags,
        pos=pos,
        noun_genders=noun_g,
        noun_numbers=noun_n,
        adj_genders=adj_g,
        adj_numbers=adj_n,
        is_verb="V" in pos,
        is_adverb="R" in pos,
        is_invariable_number=wl in _INVARIABLE_NUMBER_NOUNS,
    )


def plural_candidates(
    word: str,
    *,
    words: frozenset[str] | None = None,
    morph: dict[str, frozenset[str]] | None = None,
) -> list[str]:
    """Generate French plural candidates supporting `-al → -aux`, `-eu/-au → -x`, and exceptions."""
    wl = word.lower()
    if not wl or wl in _INVARIABLE_NUMBER_NOUNS or wl.endswith(("s", "x", "z")):
        return []
    # Hyphenated prefixed compounds (`infra-départemental` -> `infra-départementaux`).
    if "-" in wl and (words is None or wl not in words) and (morph is None or wl not in morph):
        head, tail = word.rsplit("-", 1)
        if len(head) >= 2 and len(tail) >= 4:
            tail_cands = plural_candidates(tail, words=words, morph=morph)
            return [f"{head}-{c}" for c in tail_cands]

    raw: list[str] = []
    if wl.endswith("al") and len(wl) > 2:
        cand_aux = f"{wl[:-2]}aux"
        cand_s = f"{wl}s"
        if wl in _AL_S_EXCEPTIONS:
            raw.extend((cand_s, cand_aux))
        else:
            raw.extend((cand_aux, cand_s))
    elif wl.endswith(("eau", "au", "eu")) and len(wl) > 2:
        cand_x = f"{wl}x"
        cand_s = f"{wl}s"
        if wl in _EU_AU_S_EXCEPTIONS:
            raw.extend((cand_s, cand_x))
        else:
            raw.extend((cand_x, cand_s))
    else:
        raw.extend((f"{wl}s", f"{wl}x"))

    out: list[str] = []
    seen: set[str] = set()
    for cand in raw:
        if cand in seen:
            continue
        seen.add(cand)
        if words is not None and cand not in words:
            if morph is None or cand not in morph:
                continue
        elif words is None and cand == f"{wl}x" and not wl.endswith(("eau", "au", "eu")):
            continue
        out.append(_match_case(word, cand))
    return out


def _inflect_adj_raw(wl: str, target_g: str, target_n: str) -> list[str]:
    cands: list[str] = []
    if target_n == "p":
        if wl.endswith(("s", "x", "z")):
            if target_g == "m" and wl.endswith("es"):
                if wl.endswith("euses"):
                    cands.append(wl[:-5] + "eux")
                if wl.endswith("ives"):
                    cands.append(wl[:-4] + "ifs")
                if wl.endswith("ices"):
                    cands.append(wl[:-4] + "eurs")
                if wl.endswith(("elles", "ennes", "onnes", "ettes")):
                    cands.append(wl[:-3] + "s")
                if wl.endswith("elles"):
                    cands.append(wl[:-5] + "eaux")
                if wl.endswith("ales"):
                    cands.append(wl[:-4] + "aux")
                if wl.endswith("ches"):
                    cands.append(wl[:-4] + "cs")
                cands.append(wl[:-2] + "s")
            elif target_g == "f" and not wl.endswith("es"):
                if wl.endswith("eux"):
                    cands.append(wl[:-3] + "euses")
                if wl.endswith("ifs"):
                    cands.append(wl[:-3] + "ives")
                if wl.endswith("aux"):
                    cands.append(wl[:-3] + "ales")
                if wl.endswith("cs"):
                    cands.append(wl[:-2] + "ches")
                if wl.endswith("s"):
                    stem = wl[:-1]
                    cands.append(stem + "es")
                    if stem.endswith(("el", "en", "on", "et")):
                        cands.append(stem + stem[-1] + "es")
        else:
            if target_g == "m":
                cands.extend(p.lower() for p in plural_candidates(wl))
            else:
                if wl.endswith("e"):
                    cands.append(wl + "s")
                elif wl.endswith("eux"):
                    cands.append(wl[:-3] + "euses")
                elif wl.endswith("if"):
                    cands.append(wl[:-2] + "ives")
                elif wl.endswith("c"):
                    cands.append(wl + "hes")
                else:
                    cands.append(wl + "es")
                    if wl.endswith(("el", "en", "on", "et")):
                        cands.append(wl + wl[-1] + "es")
    else:  # target_n == "s"
        base_s = wl[:-1] if wl.endswith(("s", "x")) and len(wl) > 2 else wl
        if wl.endswith("aux") and len(wl) > 3:
            cands.append(wl[:-3] + ("al" if target_g == "m" else "ale"))
        if target_g == "m":
            if base_s.endswith("euse"):
                cands.append(base_s[:-4] + "eux")
            if base_s.endswith("ive"):
                cands.append(base_s[:-3] + "if")
            if base_s.endswith("e"):
                cands.append(base_s[:-1])
                if base_s.endswith(("elle", "enne", "onne", "ette")):
                    cands.append(base_s[:-2])
            cands.append(base_s)
        else:
            if base_s.endswith("eux"):
                cands.append(base_s[:-3] + "euse")
            if base_s.endswith("if"):
                cands.append(base_s[:-2] + "ive")
            cands.append(base_s + "e")
            if base_s.endswith(("el", "en", "on", "et")):
                cands.append(base_s + base_s[-1] + "e")
            cands.append(base_s)
    return cands


def inflect_adjective(
    adj: str,
    target_g: str,
    target_n: str,
    *,
    words: frozenset[str] | None = None,
    morph: dict[str, frozenset[str]] | None = None,
) -> str | None:
    """Return the agreed form of `adj` verified against `morph` when available."""
    wl = adj.lower()
    if not wl:
        return None
    if "-" in wl and (morph is None or wl not in morph):
        head, tail = adj.rsplit("-", 1)
        if len(head) >= 2 and len(tail) >= 4:
            inf_tail = inflect_adjective(tail, target_g, target_n, words=words, morph=morph)
            return f"{head}-{inf_tail}" if inf_tail else None
    seen: set[str] = set()
    for cand in _inflect_adj_raw(wl, target_g, target_n):
        if not cand or cand == wl or cand in seen:
            continue
        seen.add(cand)
        if morph is not None:
            tr = morph_traits(cand, morph, allow_prefix_fallback=False)
            if not tr.adj_genders or not tr.adj_numbers:
                continue
            if target_g not in tr.adj_genders and "?" not in tr.adj_genders:
                continue
            if target_n not in tr.adj_numbers and "?" not in tr.adj_numbers:
                continue
        elif words is not None and cand not in words:
            continue
        return _match_case(adj, cand)
    return None


def _is_clean_adj(tr: MorphTraits) -> bool:
    return bool(tr.adj_genders and tr.adj_numbers) and not (tr.pos & _AMBIGUOUS_ADJ_POS)


def _det_gn(det_l: str) -> tuple[str | None, str | None]:
    """Return `(gender, number)` implied by a lowercase determiner token, or `(None, None)`."""
    if det_l in _PL_DETS:
        return None, "p"
    if det_l in _SG_DETS:
        if det_l in _MASC_SG_DETS:
            return "m", "s"
        if det_l in _FEM_SG_DETS:
            return "f", "s"
        return None, "s"
    return None, None


def _adj_agrees_with_earlier_head(
    all_toks: list[tuple[str, int, int]],
    noun_idx: int,
    ag: str | None,
    an: str | None,
    adj_after: Callable[[int, int], bool],
    get_traits: Callable[[str], MorphTraits],
) -> bool:
    """Return True when a nominal head before `des`/`aux`/`du`/`au` or `de/à + det` agrees with `(ag, an)`."""
    if noun_idx < 2 or not (adj_after(noun_idx - 2, noun_idx - 1) and adj_after(noun_idx - 1, noun_idx)):
        return False
    prep_l = all_toks[noun_idx - 1][0].lower().replace("’", "'")
    if prep_l in ("des", "aux", "du", "au"):
        head_idx = noun_idx - 2
    elif (
        prep_l in (_PL_DETS | _SG_DETS)
        and noun_idx >= 3
        and adj_after(noun_idx - 3, noun_idx - 2)
        and all_toks[noun_idx - 2][0].lower().replace("’", "'") in ("de", "à")
    ):
        head_idx = noun_idx - 3
    else:
        return False

    head_w = all_toks[head_idx][0]
    head_l = head_w.lower().replace("’", "'")
    head_tr = get_traits(head_w)
    prev_head_l = (
        all_toks[head_idx - 1][0].lower().replace("’", "'")
        if head_idx > 0 and adj_after(head_idx - 1, head_idx)
        else ""
    )
    det_g, det_n = _det_gn(prev_head_l)
    has_head_det = det_n is not None
    is_nominal_head = head_l not in (_BARE_PREPS | _SG_DETS | _PL_DETS) and (
        (not head_tr.tags and any(ch.isalpha() for ch in head_w))
        or (
            bool(head_tr.noun_numbers or _is_clean_adj(head_tr))
            and (not head_tr.is_verb or has_head_det)
            and not (head_tr.pos & {"P", "C", "D", "O"})
        )
    )
    if not is_nominal_head:
        return False

    head_nums = set(head_tr.noun_numbers | head_tr.adj_numbers)
    head_gens = set(head_tr.noun_genders | head_tr.adj_genders)
    if has_head_det:
        head_nums = {det_n}
        if det_g:
            head_gens = {det_g}
    if head_idx >= 2 and prev_head_l in _BARE_PREPS and adj_after(head_idx - 2, head_idx - 1):
        outer_tr = get_traits(all_toks[head_idx - 2][0])
        head_nums |= outer_tr.noun_numbers | outer_tr.adj_numbers
        head_gens |= outer_tr.noun_genders | outer_tr.adj_genders

    num_ok = not an or not head_nums or "?" in head_nums or an in head_nums
    gen_ok = not ag or not head_gens or "?" in head_gens or ag in head_gens
    return num_ok and gen_ok


def _resolve_noun_gn(
    toks: list[tuple[str, int, int]],
    idx: int,
    morph: dict[str, frozenset[str]],
) -> tuple[str | None, str | None]:
    """Return unambiguous `(gender, number)` for a noun token, using local det/adj context if `N?`."""
    word = toks[idx][0]
    word_l = word.lower()
    if word[:1].isupper() or len(word) < 2 or word_l in _NON_HEAD_EXCLUDES:
        return None, None
    if word_l == "est":
        # Bare `est` is almost always the verb *être*; treat as cardinal noun only after `un`/`cet`.
        if idx == 0 or toks[idx - 1][0].lower() not in ("un", "cet"):
            return None, None
    if word_l == "fois" and idx > 0:
        prev_tok = toks[idx - 1][0]
        if prev_tok.isdigit() or prev_tok.lower() in _MULTIPLIER_PREV:
            return None, None
    tr = morph_traits(word, morph, allow_prefix_fallback=True)
    if not tr.noun_genders or not tr.noun_numbers:
        return None, None
    other_pos = tr.pos - {"N"}
    has_left_ctx = False
    det_g: str | None = None
    det_n: str | None = None
    if idx > 0:
        prev_w = toks[idx - 1][0]
        prev_l = prev_w.lower().replace("’", "'")
        # Bare prepositions introduce complements (`mise en service générale`, `circuits de travail internes`)
        # where a following adjective may modify the head noun rather than this noun.
        if prev_l in _BARE_PREPS:
            return None, None
        det_g, det_n = _det_gn(prev_l)
        if det_n is not None:
            has_left_ctx = True
        elif prev_w.isdigit():
            has_left_ctx = True
            det_n = "s" if word_l in _MONTH_NAMES else "p"
        else:
            prev_tr = morph_traits(prev_w, morph, allow_prefix_fallback=True)
            if prev_tr.adj_genders and prev_tr.adj_numbers and not (prev_tr.pos & _AMBIGUOUS_ADJ_POS):
                # A postposed adjective on an earlier noun (`équipe locale reste attentive`)
                # does not turn a following verb homograph into a noun.
                if tr.is_verb and idx >= 2:
                    prev2_w = toks[idx - 2][0]
                    prev2_l = prev2_w.lower().replace("’", "'")
                    if prev2_l not in (_SG_DETS | _PL_DETS | _BARE_PREPS) and not prev2_w.isdigit():
                        return None, None
                has_left_ctx = True
                if prev_tr.adj_genders == frozenset({"m"}):
                    det_g = "m"
                elif prev_tr.adj_genders == frozenset({"f"}):
                    det_g = "f"
                if prev_tr.adj_numbers == frozenset({"s"}):
                    det_n = "s"
                elif prev_tr.adj_numbers == frozenset({"p"}):
                    det_n = "p"
            elif "X" in prev_tr.pos:
                has_left_ctx = True
    if other_pos and not has_left_ctx:
        return None, None
    if has_left_ctx and idx > 1 and toks[idx - 2][0].lower() in _CLITIC_PREV_WORDS:
        return None, None
    g: str | None = None
    n: str | None = None
    if tr.noun_genders == frozenset({"m"}):
        g = "m"
    elif tr.noun_genders == frozenset({"f"}):
        g = "f"
    elif tr.noun_genders == frozenset({"?"}) and det_g:
        g = det_g
    if tr.is_invariable_number:
        n = det_n
    elif tr.noun_numbers == frozenset({"s"}):
        n = "s"
    elif tr.noun_numbers == frozenset({"p"}):
        n = "p"
    elif tr.noun_numbers == frozenset({"?"}) and det_n:
        n = det_n
    return g, n


def _match_case(template: str, replacement: str) -> str:
    if template.isupper() and len(template) > 1:
        return replacement.upper()
    if template[:1].isupper() and template[1:].islower():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _build_context(text: str, start: int, end: int, window: int = 24) -> str:
    lo = max(0, start - window)
    hi = min(len(text), end + window)
    prefix = "…" if lo > 0 else ""
    suffix = "…" if hi < len(text) else ""
    snippet = text[lo:hi].replace("\n", " ")
    return f"{prefix}{snippet}{suffix}"


_ROMAN_NUMERAL_RE = re.compile(r"^[IVXLCDM]+(?:er|re|e|es|ème|èmes)?$")


def _is_elidable_target(word: str) -> bool:
    if _ROMAN_NUMERAL_RE.fullmatch(word):
        return False
    wl = word.lower().replace("’", "'")
    if not wl:
        return False
    # Check base stem for hyphenated compounds like `avant-bras`.
    base = wl.split("-", 1)[0]
    if base in H_ASPIRE_WORDS or base in NO_ELISION_WORDS or wl in H_ASPIRE_WORDS or wl in NO_ELISION_WORDS:
        return False
    first = wl[0]
    if first in _VOWEL_CHARS:
        return True
    if first == "h":
        return True
    return False


def _prev_word(text: str, pos: int) -> str:
    i = pos - 1
    while i >= 0 and text[i].isspace():
        i -= 1
    if i < 0:
        return ""
    if text[i] in ("'", "’"):
        j = i - 1
        while j >= 0 and text[j].isalpha():
            j -= 1
        return text[j + 1 : i + 1].lower().replace("’", "'")
    j = i
    while j >= 0 and text[j].isalpha():
        j -= 1
    return text[j + 1 : i + 1].lower()


def _looks_like_url_or_time(text: str, start: int, end: int) -> bool:
    ch = text[start:end]
    if ch == ":":
        if start > 0 and text[start - 1].isdigit() and end < len(text) and text[end : end + 1].isdigit():
            return True
        if text[end : end + 2] == "//":
            return True
    return False


def run_lite_rules(
    text: str,
    *,
    words: frozenset[str],
    source_terms: frozenset[str] = frozenset(),
    mode: str = "prose",
    morph: dict[str, frozenset[str]] | None = None,
) -> tuple[list[dict[str, Any]], set[tuple[int, int]]]:
    """Run all deterministic rules and return `(matches, covered_spans)`.

    `covered_spans` contains character ranges already claimed by a specific rule
    (e.g. `FR_CEDILLA_RULE`, `FR_EN_LEAK`, `FR_CJK_LEAK`) so the spelling pass does
    not emit duplicate `FR_SPELLING_RULE` alerts for the same token.
    """
    matches: list[dict[str, Any]] = []
    covered_spans: set[tuple[int, int]] = set()
    text_l = text.lower()

    def _add(
        rule: str,
        message: str,
        start: int,
        end: int,
        replacements: list[str],
        *,
        claim_span: bool = False,
    ) -> None:
        matches.append(
            {
                "rule": rule,
                "message": message,
                "context": _build_context(text, start, end),
                "replacements": replacements[:3],
            }
        )
        if claim_span:
            covered_spans.add((start, end))

    # 1b. Missing contractions: `de le` -> `du`/`de l'`, `de les` -> `des`, `à le` -> `au`/`à l'`, `à les` -> `aux`.
    # Run before 1a so `de le enfant` emits a single `de l'enfant` alert rather than two conflicting ones.
    elision_spans: list[tuple[int, int]] = []
    for m in _DE_A_LE_RE.finditer(text):
        prep, art, nxt = m.group(1), m.group(2), m.group(3)
        nxt_l = nxt.lower().replace("’", "'")
        # Skip pronoun `le`/`les` before infinitives or clitics (`de le faire`, `à le voir`),
        # while keeping pure nouns ending in `-er`/`-ir`/`-re`/`-oir` (`de le dossier`, `à le soir`).
        if nxt_l in _PRONOUN_FOLLOW_WORDS:
            continue
        if nxt_l.endswith(("er", "ir", "re", "oir")):
            tags_nxt = morph.get(nxt_l) if morph else None
            if not tags_nxt or "V" in tags_nxt:
                continue
        key = (prep.lower(), art.lower())
        if key == ("de", "le"):
            if _is_elidable_target(nxt):
                repl = f"{_match_case(prep, 'de')} l'{nxt}"
            else:
                repl = f"{_match_case(prep, 'du')} {nxt}"
        elif key == ("de", "les"):
            repl = f"{_match_case(prep, 'des')} {nxt}"
        elif key == ("à", "le"):
            if _is_elidable_target(nxt):
                repl = f"{_match_case(prep, 'à')} l'{nxt}"
            else:
                repl = f"{_match_case(prep, 'au')} {nxt}"
        else:  # ("à", "les")
            repl = f"{_match_case(prep, 'aux')} {nxt}"
        _add(
            "FR_ELISION_RULE",
            f"Forme à fusionner : « {prep} {art} » → « {repl.rsplit(' ', 1)[0]} ».",
            m.start(),
            m.end(),
            [repl],
        )
        elision_spans.append((m.start(), m.end()))

    # 1a. Invalid elisions: `le`/`la`/`du`/`au` + vowel or `h` muet.
    for m in _ELISION_DET_RE.finditer(text):
        if any(m.start() < c_end and c_start < m.end() for c_start, c_end in elision_spans):
            continue
        det, nxt = m.group(1), m.group(2)
        det_l = det.lower()
        if not _is_elidable_target(nxt):
            continue
        if det_l in ("le", "la"):
            repl = _match_case(det, "l'") + nxt
        elif det_l == "du":
            repl = _match_case(det, "de l'") + nxt
        else:  # "au"
            repl = _match_case(det, "à l'") + nxt
        _add(
            "FR_ELISION_RULE",
            f"Apostrophe attendue : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
        )

    # 1a-bis. Invalid elision before `h` aspiré (`d'haricots` -> `de haricots`, `l'haricot` -> `le haricot`).
    for m in _H_ASPIRE_ELISION_RE.finditer(text):
        prefix, word = m.group(1), m.group(2)
        if word.lower() not in H_ASPIRE_WORDS:
            continue
        pref_l = prefix.lower().replace("’", "'")
        cap = (lambda w: w.upper() if word.isupper() else w.capitalize()) if prefix[0].isupper() else (lambda w: w)
        if pref_l == "d'":
            repls = [f"{cap('de')} {word}"]
        elif pref_l == "qu'":
            repls = [f"{cap('que')} {word}"]
        elif pref_l == "l'":
            # Use morph gender when unambiguous; otherwise suggest both articles.
            tags_h = morph.get(word.lower()) if morph else None
            g_h = {t[1] for t in tags_h if t.startswith("N") and len(t) == 3} if tags_h else set()
            if g_h == {"m"}:
                repls = [f"{cap('le')} {word}"]
            elif g_h == {"f"}:
                repls = [f"{cap('la')} {word}"]
            else:
                repls = [f"{cap('le')} {word}", f"{cap('la')} {word}"]
        else:
            continue
        sugg = " ou ".join(f"« {r} »" for r in repls)
        _add(
            "FR_ELISION_RULE",
            f"Pas d’apostrophe devant ce mot : « {m.group(0)} » → {sugg}.",
            m.start(),
            m.end(),
            repls,
            claim_span=True,
        )

    # 1c. Reversed/broken contractions (`du l'`, `du la`, `du les`, `au l'`, `au la`, `au les`, `Du plus,`).
    for m in _BAD_CONTRACT_RE.finditer(text):
        prep, art = m.group(1), m.group(2)
        prep_l, art_l = prep.lower(), art.lower().replace("’", "'")
        if (prep_l, art_l) == ("du", "la"):
            repl = f"{_match_case(prep, 'de')} {art}"
        elif (prep_l, art_l) == ("du", "l'"):
            repl = f"{_match_case(prep, 'de')} {art}"
        elif (prep_l, art_l) == ("du", "les"):
            repl = _match_case(prep, "des")
        elif (prep_l, art_l) == ("au", "la"):
            repl = f"{_match_case(prep, 'à')} {art}"
        elif (prep_l, art_l) == ("au", "l'"):
            repl = f"{_match_case(prep, 'à')} {art}"
        else:  # ("au", "les")
            repl = _match_case(prep, "aux")
        _add(
            "FR_ELISION_RULE",
            f"Forme incorrecte : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    for m in _DU_PLUS_RE.finditer(text):
        du_tok, plus_tok = m.group(1), m.group(2)
        repl = f"{_match_case(du_tok, 'de')} {plus_tok}"
        _add(
            "FR_ELISION_RULE",
            f"Expression incorrecte : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    # 1d. Isolated `I` at sentence start before a lowercase French word (typo for `Il`).
    for m in _CAP_I_TYPO_RE.finditer(text):
        s, e = m.start(1), m.end(1)
        _add(
            "FR_HOMOPHONE_SYNTAX",
            "Mot incomplet en début de phrase : « I » → « Il ».",
            s,
            e,
            ["Il"],
            claim_span=True,
        )

    # 1e. `ma`/`ta`/`sa` before vowel or silent `h` (`sa intransigeance` -> `son intransigeance`).
    for m in _MA_TA_SA_RE.finditer(text):
        det, nxt = m.group(1), m.group(2)
        if not _is_elidable_target(nxt):
            continue
        # Skip uppercase acronyms or proper nouns like `MA France` / `SA Alice` / `sa ONG` / `ma EDF`.
        if (_ACRONYM_RE.fullmatch(det) and len(det) == 2) or (
            _ACRONYM_RE.fullmatch(nxt) and sum(ch != "-" for ch in nxt) >= 2
        ):
            continue
        det_l = det.lower()
        base = {"ma": "mon", "ta": "ton", "sa": "son"}[det_l]
        repl = f"{_match_case(det, base)} {nxt}"
        _add(
            "FR_ELISION_RULE",
            f"Forme à adapter devant voyelle ou h : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    # 1f. Orphan negation apostrophe missing `n` (`'a pas` -> `n'a pas`).
    for m in _ORPHAN_NEG_RE.finditer(text):
        repl = f"n{m.group(0)}"
        _add(
            "FR_HOMOPHONE_SYNTAX",
            f"Négation incomplète : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    # 1g. Local determiner-noun gender/number agreement (strictly unambiguous pure nouns).
    if morph:
        for m in _DET_NOUN_RE.finditer(text):
            det, noun = m.group(1), m.group(2)
            # Skip capitalized proper nouns / acronyms / sentence-initial noise on the noun.
            if noun[:1].isupper() or len(noun) < 2:
                continue
            # Skip already claimed spans (e.g. `FR_ELISION_RULE`).
            if any(m.start() < c_end and c_start < m.end() for c_start, c_end in covered_spans):
                continue
            det_l = det.lower()
            noun_l = noun.lower()
            # Guard against object pronouns `le`/`la`/`les` after subject/clitic pronouns.
            if det_l in ("le", "la", "les"):
                pw = _prev_word(text, m.start())
                if pw in _CLITIC_PREV_WORDS:
                    continue
            # Skip determiner `SA` / `MA` uppercase acronyms.
            if _ACRONYM_RE.fullmatch(det) and len(det) == 2:
                continue
            tags = morph.get(noun_l)
            if not tags:
                continue
            noun_tags = {t for t in tags if t.startswith("N") and len(t) == 3}
            if not noun_tags:
                continue
            # Allow pure nouns for any determiner; allow N/V homographs (e.g. `contrôle`, `règle`)
            # only after unambiguous determiners (never clitic-capable `le`/`la`/`les`).
            other_tags = tags - noun_tags
            if other_tags and not (det_l in _UNAMBIGUOUS_DETS and other_tags <= {"V"}):
                continue
            genders = {t[1] for t in noun_tags}
            numbers = {t[2] for t in noun_tags}
            if "?" in genders or "?" in numbers:
                continue

            # Skip `le/la/du/au/mon/ton/son/ma/ta/sa` gender check before elidable vowel/h
            # (French requires `mon`/`ton`/`son` before feminine nouns starting with vowel/silent `h`).
            if det_l in _MASC_SG_DETS and genders == {"f"} and numbers == {"s"}:
                if (
                    det_l in ("le", "la", "du", "au", "mon", "ton", "son", "ma", "ta", "sa")
                    and _is_elidable_target(noun)
                ):
                    continue
                new_det = _match_case(det, _MASC_SG_DETS[det_l])
                repl = f"{new_det} {noun}"
                _add(
                    "FR_AGREEMENT_RULE",
                    f"Accord au féminin attendu : « {m.group(0)} » → « {repl} » (« {noun} » est féminin).",
                    m.start(),
                    m.end(),
                    [repl],
                    claim_span=True,
                )
            elif det_l in _FEM_SG_DETS and genders == {"m"} and numbers == {"s"}:
                if det_l in ("le", "la", "ma", "ta", "sa") and _is_elidable_target(noun):
                    continue
                target_det = _FEM_SG_DETS[det_l]
                if det_l == "cette" and _is_elidable_target(noun):
                    target_det = "cet"
                new_det = _match_case(det, target_det)
                repl = f"{new_det} {noun}"
                _add(
                    "FR_AGREEMENT_RULE",
                    f"Accord au masculin attendu : « {m.group(0)} » → « {repl} » (« {noun} » est masculin).",
                    m.start(),
                    m.end(),
                    [repl],
                    claim_span=True,
                )
            elif (
                det_l in _SG_DETS
                and numbers == {"p"}
                and noun_l.endswith(("s", "x", "z"))
                and noun_l not in _INVARIABLE_NUMBER_NOUNS
            ):
                # Skip compound numerals ending in `et un`/`et une` (including hyphenated forms).
                if det_l in ("un", "une") and _COMPOUND_NUM_ET_RE.search(text[: m.start()]):
                    continue
                # Only fire singular det + unambiguous plural noun (e.g. `une bêches`).
                cand_sg = noun_l[:-1] if noun_l.endswith(("s", "x")) else ""
                repls = [f"{det} {cand_sg}"] if cand_sg and cand_sg in words else []
                msg_sg = (
                    f"Désaccord singulier/pluriel : « {m.group(0)} » → « {repls[0]} »."
                    if repls
                    else f"Désaccord singulier/pluriel : « {m.group(0)} » (« {noun} » est au pluriel)."
                )
                _add(
                    "FR_AGREEMENT_RULE",
                    msg_sg,
                    m.start(),
                    m.end(),
                    repls,
                    claim_span=True,
                )
            elif det_l in _PL_DETS and numbers == {"s"} and not noun_l.endswith(("s", "x", "z")):
                # Only fire plural det + unambiguous singular noun (e.g. `les racine`).
                repls = []
                if f"{noun_l}s" in words:
                    repls.append(f"{det} {noun}s")
                elif f"{noun_l}x" in words:
                    repls.append(f"{det} {noun}x")
                msg_pl = (
                    f"Accord au pluriel attendu : « {m.group(0)} » → « {repls[0]} »."
                    if repls
                    else f"Désaccord singulier/pluriel : « {m.group(0)} » (« {noun} » est au singulier)."
                )
                _add(
                    "FR_AGREEMENT_RULE",
                    msg_pl,
                    m.start(),
                    m.end(),
                    repls,
                    claim_span=True,
                )

    # 1h & 1i. Postposed `nom + (adv?) + adj` and coordinated `nom_pl + adj_sg + et/ou + adj_sg`.
    if morph:
        all_toks = [(m.group(0), m.start(), m.end()) for m in _CLAUSE_TOKEN_RE.finditer(text)]
        used_adj_idx: set[int] = set()
        n_toks = len(all_toks)
        traits_cache: dict[str, MorphTraits] = {}

        def _get_traits(w: str) -> MorphTraits:
            wl = w.lower()
            cached = traits_cache.get(wl)
            if cached is not None:
                return cached
            tr = morph_traits(w, morph, allow_prefix_fallback=True)
            traits_cache[wl] = tr
            return tr

        def _adj_after(i: int, j: int) -> bool:
            return bool(_GAP_SPACE_RE.fullmatch(text[all_toks[i][2] : all_toks[j][1]]))

        for i in range(n_toks - 1):
            if i in used_adj_idx:
                continue
            noun_w, noun_s, _noun_e = all_toks[i]
            if noun_w[:1].isupper() or len(noun_w) < 2:
                continue
            if not _get_traits(noun_w).noun_numbers:
                continue
            if not _adj_after(i, i + 1):
                continue
            # Coordinated motif first: `nom_pl + adj_sg + et/ou + adj_sg`.
            if (
                i + 3 < n_toks
                and all_toks[i + 2][0].lower() in ("et", "ou")
                and _adj_after(i + 1, i + 2)
                and _adj_after(i + 2, i + 3)
            ):
                adj1_w, adj1_s, _adj1_e = all_toks[i + 1]
                conj_w = all_toks[i + 2][0]
                adj2_w, _adj2_s, adj2_e = all_toks[i + 3]
                if not adj1_w[:1].isupper() and not adj2_w[:1].isupper():
                    ng, nn = _resolve_noun_gn(all_toks, i, morph)
                    if nn == "p":
                        t1 = _get_traits(adj1_w)
                        t2 = _get_traits(adj2_w)
                        if (
                            _is_clean_adj(t1)
                            and _is_clean_adj(t2)
                            and t1.adj_numbers == frozenset({"s"})
                            and t2.adj_numbers == frozenset({"s"})
                        ):
                            p1 = plural_candidates(adj1_w, words=words, morph=morph)
                            p2 = plural_candidates(adj2_w, words=words, morph=morph)
                            if not p1:
                                inf1 = inflect_adjective(adj1_w, ng or "m", "p", words=words, morph=morph)
                                p1 = [inf1] if inf1 else []
                            if not p2:
                                inf2 = inflect_adjective(adj2_w, ng or "m", "p", words=words, morph=morph)
                                p2 = [inf2] if inf2 else []
                            if p1 and p2:
                                span_txt = text[adj1_s:adj2_e]
                                repl = f"{p1[0]} {conj_w} {p2[0]}"
                                if not any(adj1_s < c_end and c_start < adj2_e for c_start, c_end in covered_spans):
                                    msg = (
                                        f"Pluriel attendu : « {span_txt} » → « {repl} » "
                                        f"(accord avec « {noun_w} »)."
                                    )
                                    _add("FR_AGREEMENT_RULE", msg, adj1_s, adj2_e, [repl], claim_span=False)
                                used_adj_idx.update({i, i + 1, i + 2, i + 3})
                                continue

            # Simple postposed motif: `nom + (adv?) + adj`.
            adj_idx = i + 1
            mid_tok = all_toks[i + 1][0]
            if mid_tok[:1].isupper() or len(mid_tok) < 2:
                continue
            mid_tr = _get_traits(mid_tok)
            if (
                mid_tr.is_adverb
                and i + 2 < n_toks
                and (mid_tr.pos == frozenset({"R"}) or mid_tok.lower().endswith("ment"))
                and _adj_after(i + 1, i + 2)
            ):
                adj_idx = i + 2
                adj_w, adj_s, adj_e = all_toks[adj_idx]
                if adj_w[:1].isupper() or len(adj_w) < 2:
                    continue
                adj_tr = _get_traits(adj_w)
            else:
                adj_w, adj_s, adj_e = all_toks[adj_idx]
                adj_tr = mid_tr
            if adj_idx in used_adj_idx or not _is_clean_adj(adj_tr):
                continue
            ng, nn = _resolve_noun_gn(all_toks, i, morph)
            if not ng and not nn:
                continue
            if any(noun_s < c_end and c_start < adj_e for c_start, c_end in covered_spans):
                continue
            ag = next(iter(adj_tr.adj_genders)) if len(adj_tr.adj_genders) == 1 else None
            an = next(iter(adj_tr.adj_numbers)) if len(adj_tr.adj_numbers) == 1 else None
            if ag == "?":
                ag = None
            if an == "?":
                an = None
            bad_num = bool(nn and an and nn != an)
            bad_gen = bool(ng and ag and ng != ag)
            if not bad_num and not bad_gen:
                continue
            # Coordinated singular nouns (`affluence et saturation possibles`) take a plural adj.
            if (
                bad_num
                and nn == "s"
                and an == "p"
                and i >= 2
                and all_toks[i - 1][0].lower() in ("et", "ou", "ni")
            ):
                bad_num = False
                if not bad_gen:
                    continue
            # Prepositional complement (`investissement local des opérateurs très variable`,
            # `niveau de qualité de ces opérateurs très variable`, `accès aux services très limité`):
            # skip when an earlier nominal head before `des`/`aux`/`du`/`au` (or `de/à + det`)
            # is compatible with `(ag, an)`.
            if _adj_agrees_with_earlier_head(all_toks, i, ag, an, _adj_after, _get_traits):
                continue
            # Require target form to resolve cleanly against `morph` when gender/number are both known.
            target_g = ng or ag or "m"
            target_n = nn or an or "s"
            repl = inflect_adjective(adj_w, target_g, target_n, words=words, morph=morph)
            if repl:
                _add(
                    "FR_AGREEMENT_RULE",
                    f"Accord attendu : « {adj_w} » → « {repl} » (avec « {noun_w} »).",
                    adj_s,
                    adj_e,
                    [repl],
                    claim_span=False,
                )
                used_adj_idx.add(adj_idx)

    # 2. Missing cedillas on `-cer` verb forms (verified against MPL-2.0 lexicon).
    for m in _CER_CANDIDATE_RE.finditer(text):
        tok = m.group(0)
        tok_l = tok.lower()
        if tok_l in words or (source_terms and tok in source_terms):
            continue
        stem_l = m.group(1).lower()
        if f"{stem_l}cer" not in words:
            continue
        cand_l = f"{stem_l}ç{m.group(2).lower()}"
        if cand_l in words:
            repl = _match_case(tok, cand_l)
            _add(
                "FR_CEDILLA_RULE",
                f"Cédille manquante : « {tok} » → « {repl} ».",
                m.start(),
                m.end(),
                [repl],
                claim_span=True,
            )

    # 3a. Straight ASCII quotes -> French guillemets.
    for m in _STRAIGHT_QUOTES_RE.finditer(text):
        inner = m.group(1).strip()
        if not inner:
            continue
        _add(
            "FR_TYPOGRAPHY_QUOTES",
            "Guillemets français « » attendus à la place des guillemets droits.",
            m.start(),
            m.end(),
            [f"«\u00a0{inner}\u00a0»"],
        )

    # 3b. Missing space before French double punctuation (`; : ? !`).
    for m in _MISSING_SPACE_PUNCT_RE.finditer(text):
        if _looks_like_url_or_time(text, m.start(1), m.end(1)):
            continue
        punct = m.group(1)
        _add(
            "FR_TYPOGRAPHY_SPACING",
            f"Espace insécable attendue avant « {punct} ».",
            m.start(1),
            m.end(1),
            [f"\u00a0{punct}"],
        )

    # 3c. Stylistic comma rule (strict mode only; suppressed in prose mode).
    if mode == "strict":
        for m in _STRICT_COMMA_START_RE.finditer(text):
            adv = m.group(1)
            _add(
                "DEBUT_PHRASE_VIRGULE",
                f"Virgule recommandée après « {adv} » en début de phrase.",
                m.start(1),
                m.end(1),
                [f"{adv},"],
            )

    # 4a. Intrusive CJK / Hanzi characters.
    for m in _CJK_RE.finditer(text):
        _add(
            "FR_CJK_LEAK",
            f"Caractère chinois ou japonais intrusif : « {m.group(0)} » (à supprimer ou traduire).",
            m.start(),
            m.end(),
            [],
            claim_span=True,
        )

    # 4b. Intrusive English leaks.
    for m in _INTRUSIVE_EN_RE.finditer(text):
        tok = m.group(0)
        if source_terms and tok in source_terms:
            continue
        _add(
            "FR_EN_LEAK",
            f"Mot anglais intrusif : « {tok} » (à traduire en français).",
            m.start(),
            m.end(),
            [],
            claim_span=True,
        )

    # 4c. High-precision anglicism calques.
    for pat, repl in _FR_CALQUE_REPLACEMENTS:
        for m in pat.finditer(text):
            _add(
                "FR_CALQUE",
                f"Tournure copiée de l’anglais : « {m.group(0)} » → « {repl} ».",
                m.start(),
                m.end(),
                [repl],
            )
    for m in _ADRESSER_CALQUE_RE.finditer(text):
        verb, obj = m.group(1), m.group(2)
        repl = f"{_match_case(verb, 'traiter')} {obj}"
        _add(
            "FR_CALQUE",
            f"Tournure copiée de l’anglais : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
        )

    # 6. Accented capital starters (`À`, `Ça`, `Êtes`, interrogative `Où`).
    for m in _CAP_A_RE.finditer(text):
        _add(
            "FR_ACCENTED_CAP",
            "Accent attendu sur la majuscule : « A » → « À ».",
            m.start(1),
            m.end(1),
            ["À"],
        )
    for m in _CAP_CA_RE.finditer(text):
        _add(
            "FR_ACCENTED_CAP",
            "Cédille attendue sur la majuscule : « Ca » → « Ça ».",
            m.start(1),
            m.end(1),
            ["Ça"],
        )
    for m in _CAP_ETES_RE.finditer(text):
        tok = m.group(1)
        repl = "Ê" + tok[1:]
        _add(
            "FR_ACCENTED_CAP",
            f"Accent attendu sur la majuscule : « {tok} » → « {repl} ».",
            m.start(1),
            m.end(1),
            [repl],
            claim_span=True,
        )
    for m in _CAP_OU_INTERROG_RE.finditer(text):
        _add(
            "FR_ACCENTED_CAP",
            "Accent attendu dans une question : « Ou » → « Où ».",
            m.start(1),
            m.end(1),
            ["Où"],
        )

    # 7. High-precision French homophone / syntax / confusion pairs.
    for m in _QUAND_AU_RE.finditer(text):
        quand_tok, prep = m.group(1), m.group(2)
        quant_tok = _match_case(quand_tok, "quant")
        _add(
            "FR_HOMOPHONE_SYNTAX",
            f"Confusion probable : « {quand_tok} {prep} » → « {quant_tok} {prep} ».",
            m.start(1),
            m.end(1),
            [quant_tok],
        )
    for m in _A_TORD_RE.finditer(text):
        lead, tord_tok = m.group(1), m.group(2)
        tort_tok = _match_case(tord_tok, "tort")
        if lead.lower() == "a":
            prev = _prev_word(text, m.start(1))
            if prev in _TORD_SUBJECT_PREV:
                _add(
                    "FR_HOMOPHONE_SYNTAX",
                    f"Orthographe incorrecte : « {tord_tok} » → « {tort_tok} ».",
                    m.start(2),
                    m.end(2),
                    [tort_tok],
                )
            else:
                _add(
                    "FR_HOMOPHONE_SYNTAX",
                    f"Expression incorrecte : « {m.group(0)} » → « à {tort_tok} ».",
                    m.start(1),
                    m.end(2),
                    [f"à {tort_tok}"],
                )
        else:
            _add(
                "FR_HOMOPHONE_SYNTAX",
                f"Orthographe incorrecte : « {tord_tok} » → « {tort_tok} ».",
                m.start(2),
                m.end(2),
                [tort_tok],
            )
    for m in _DAVANTAGE_DE_RE.finditer(text):
        prev = _prev_word(text, m.start(1))
        if prev in _DAVANTAGE_PREV_EXCLUDE:
            continue
        src = m.group(1)
        repl = _match_case(src, "davantage")
        _add(
            "FR_HOMOPHONE_SYNTAX",
            f"Confusion probable : « {src} {m.group(2)} » → « {repl} {m.group(2)} ».",
            m.start(1),
            m.end(1),
            [repl],
        )
    if "sens" in text_l:
        for m in _SENSE_INF_RE.finditer(text):
            sense_tok, inf_tok = m.group(1), m.group(2)
            if inf_tok.lower() in _NON_VERB_ER_WORDS:
                continue
            repl = _match_case(sense_tok, "c" + sense_tok[1:])
            _add(
                "FR_HOMOPHONE_SYNTAX",
                f"Confusion fréquente : « {sense_tok} » → « {repl} » (au sens de « supposé »).",
                m.start(1),
                m.end(1),
                [repl],
            )
    for m in _PALLIER_PREP_RE.finditer(text):
        verb, prep = m.group(1), m.group(2)
        prep_l = " ".join(prep.lower().replace("’", "'").split())
        if prep_l == "au":
            repl = f"{verb} le"
        elif prep_l == "aux":
            repl = f"{verb} les"
        elif prep_l == "à la":
            repl = f"{verb} la"
        elif prep_l == "à l'":
            repl = f"{verb} l'"
        else:
            repl = verb
        _add(
            "FR_HOMOPHONE_SYNTAX",
            f"Tournure incorrecte : « {m.group(0)} » → « {repl} » (« pallier » s’utilise sans « à »).",
            m.start(1),
            m.end(2),
            [repl],
        )
    for m in _SE_RAPPELER_DE_RE.finditer(text):
        _add(
            "FR_HOMOPHONE_SYNTAX",
            f"Mot en trop dans « {m.group(0)} » : supprimer « {m.group(3)} » (on dit « se rappeler quelque chose »).",
            m.start(3),
            m.end(3),
            [""],
        )
    if "eut" in text_l:
        for m in _AVOIR_EUT_RE.finditer(text):
            eut_tok = m.group(2)
            eu_tok = _match_case(eut_tok, "eu")
            _add(
                "FR_HOMOPHONE_SYNTAX",
                f"Forme incorrecte : « {eut_tok} » → « {eu_tok} » (après « {m.group(1)} »).",
                m.start(2),
                m.end(2),
                [eu_tok],
            )

    # 5a. `vous` + 2nd-person singular verb (`vous es`, `vous as`, `vous fais`, ...).
    for m in _VOUS_2SG_RE.finditer(text):
        prev = _prev_word(text, m.start())
        if prev in _PRECEDING_SUBJECT_WORDS or prev == "j'":
            continue
        pron, clitic, verb = m.group(1), m.group(2), m.group(3)
        fixed_verb = _match_case(verb, _VOUS_2SG_FIXES[verb.lower()])
        repl = f"{pron} {clitic} {fixed_verb}" if clitic else f"{pron} {fixed_verb}"
        _add(
            "FR_VOUS_AGREEMENT",
            f"Verbe mal accordé : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
        )

    # 5b. Infinitive verb (`-er`, `-ir`, `-re`, `-oir`) directly after `qui/il/elle/on/ils/elles se/s'`.
    if " se " in text_l or "s'" in text_l or "s’" in text_l:
        for m in _SE_INF_RE.finditer(text):
            subj, neg, refl, verb = m.group(1), m.group(2), m.group(3), m.group(4)
            verb_l = verb.lower()
            subj_is_pl = subj.lower() in ("ils", "elles")
            if verb_l.endswith("er"):
                if verb_l in _NON_VERB_ER_WORDS:
                    continue
                stem = verb_l[:-2]
                ending = "ent" if subj_is_pl else "e"
                cand_l = stem + ending
                if cand_l not in words:
                    # Handle `-eCer` stem-changing verbs (`lever` -> `lève`, `mener` -> `mène`).
                    alt_stem = re.sub(r"e([^aeiouyàâäéèêëîïôöùûü]+)$", r"è\1", stem)
                    if alt_stem != stem and (alt_stem + ending) in words:
                        cand_l = alt_stem + ending
                    else:
                        continue
            elif verb_l in _SE_INF_NON_ER_FIXES:
                sg_form, pl_form = _SE_INF_NON_ER_FIXES[verb_l]
                cand_l = pl_form if subj_is_pl else sg_form
            else:
                continue
            fixed_verb = _match_case(verb, cand_l)
            sep = "" if refl.endswith(("'", "’")) else " "
            repl = (
                f"{subj} {neg} {refl}{sep}{fixed_verb}" if neg else f"{subj} {refl}{sep}{fixed_verb}"
            )
            _add(
                "FR_SE_INFINITIVE",
                f"Verbe à conjuguer : « {m.group(0)} » → « {repl} ».",
                m.start(),
                m.end(),
                [repl],
            )

    # 5c. Short-window subject-verb agreement & bare past participle (Ticket 15).
    for m in _SV_PRON_VERB_RE.finditer(text):
        subj, verb = m.group(1), m.group(2)
        subj_l = subj.lower()
        verb_l = verb.lower()
        prev_idx = m.start(1)
        prev = _prev_word(text, prev_idx)
        # Skip object clitics (`il nous parle`, `ce projet nous a permis`).
        if subj_l == "nous":
            if prev in _PRECEDING_SUBJECT_WORDS or prev == "j'":
                continue
            before = text[:prev_idx].rstrip()
            if before and before[-1] not in ".;:!?,(«—–-\n" and prev not in _NOUS_SUBJECT_LEAD_WORDS:
                continue
        elif prev in ("de", "d'", "d’", "à", "en", "pour", "sans", "chez", "par", "avec"):
            continue
        group = (
            "3sg" if subj_l in ("il", "elle", "on") else
            "3pl" if subj_l in ("ils", "elles") else
            subj_l
        )
        fixes = _SV_PRON_FIXES.get(group)
        if fixes and verb_l in fixes:
            fixed = _match_case(verb, fixes[verb_l])
            _add(
                "FR_SUBJECT_VERB_AGREEMENT",
                f"Verbe mal accordé : « {verb} » → « {fixed} » (avec « {subj} »).",
                m.start(2),
                m.end(2),
                [fixed],
            )
            continue
        if morph and len(verb_l) >= 5:
            tr_v = morph_traits(verb_l, morph)
            if tr_v.pos == frozenset({"V"}):
                if (
                    group == "3sg"
                    and verb_l.endswith("ent")
                    and not verb_l.endswith(("ient", "sent", "ment", "issent"))
                    and verb_l[:-2] in words
                ):
                    fixed = _match_case(verb, verb_l[:-2])
                    _add(
                        "FR_SUBJECT_VERB_AGREEMENT",
                        f"Verbe mal accordé : « {verb} » → « {fixed} » (avec « {subj} »).",
                        m.start(2),
                        m.end(2),
                        [fixed],
                    )
                elif (
                    group == "3sg"
                    and verb_l.endswith("issent")
                    and f"{verb_l[:-5]}t" in words
                ):
                    fixed = _match_case(verb, f"{verb_l[:-5]}t")
                    _add(
                        "FR_SUBJECT_VERB_AGREEMENT",
                        f"Verbe mal accordé : « {verb} » → « {fixed} » (avec « {subj} »).",
                        m.start(2),
                        m.end(2),
                        [fixed],
                    )
                elif group == "3pl" and verb_l.endswith("e") and f"{verb_l}nt" in words:
                    fixed = _match_case(verb, f"{verb_l}nt")
                    _add(
                        "FR_SUBJECT_VERB_AGREEMENT",
                        f"Verbe mal accordé : « {verb} » → « {fixed} » (avec « {subj} »).",
                        m.start(2),
                        m.end(2),
                        [fixed],
                    )
                elif group == "nous" and verb_l.endswith("ent") and f"{verb_l[:-3]}ons" in words:
                    fixed = _match_case(verb, f"{verb_l[:-3]}ons")
                    _add(
                        "FR_SUBJECT_VERB_AGREEMENT",
                        f"Verbe mal accordé : « {verb} » → « {fixed} » (avec « {subj} »).",
                        m.start(2),
                        m.end(2),
                        [fixed],
                    )

    if morph and any(k in text_l for k in (" ont", "'ont", "’ont", " sont")):
        for m in _SV_NOMINAL_AUX_RE.finditer(text):
            det, noun, neg, aux = m.group(1), m.group(2), m.group(3), m.group(4)
            det_l = det.lower()
            noun_l = noun.lower()
            if noun_l in _SV_COLLECTIVE_NOUNS:
                continue
            prev = _prev_word(text, m.start(1))
            if prev in _SV_PREP_BEFORE_NOMINAL:
                continue
            if det_l not in ("aucun", "aucune", "chaque", "nul", "nulle"):
                before = text[: m.start(1)].rstrip()
                if before and before[-1] not in ".;:!?,(«—–-\n" and prev not in _NOUS_SUBJECT_LEAD_WORDS:
                    continue
            tr_n = morph_traits(noun_l, morph)
            if tr_n.noun_numbers != frozenset({"s"}) or tr_n.is_invariable_number:
                continue
            if det_l in ("aucun", "aucune", "chaque", "nul", "nulle") or "V" not in tr_n.pos:
                fixed = _match_case(aux, _SV_AUX_SING_MAP[aux.lower()])
                _add(
                    "FR_SUBJECT_VERB_AGREEMENT",
                    f"Verbe mal accordé : « {aux} » → « {fixed} » (avec « {det} {noun} » au singulier).",
                    m.start(4),
                    m.end(4),
                    [fixed],
                )

    if any(p in text_l for p in (" lui ", " leur ", " nous ", " vous ", " me ", " te ")):
        for m in _ORPHAN_PP_COORD_RE.finditer(text):
            if _ORPHAN_PP_PASSIVE_FOLLOW_RE.match(text[m.end() :]):
                continue
            conj, pron, pp = m.group(1), m.group(2), m.group(3)
            _add(
                "FR_ORPHAN_PARTICIPLE",
                f"Verbe incomplet : « {conj} {pron} {pp} » (vérifier s’il manque « avoir » ou « être »).",
                m.start(1),
                m.end(3),
                [],
            )
        for m in _ORPHAN_PP_SUBJ_RE.finditer(text):
            subj, pron, pp = m.group(1), m.group(2), m.group(3)
            pp_l = pp.lower()
            if pp_l not in _ORPHAN_PP_WORDS_SET and morph:
                tr_pp = morph_traits(pp_l, morph)
                if not tr_pp.is_verb or tr_pp.noun_genders or tr_pp.adj_genders:
                    continue
            _add(
                "FR_ORPHAN_PARTICIPLE",
                f"Verbe incomplet : « {subj} {pron} {pp} » (vérifier s’il manque « avoir » ou « être »).",
                m.start(3),
                m.end(3),
                [],
            )

    # 5d. Explicit subjunctive triggers followed by wrong indicative (Ticket 17).
    if "que" in text_l or "qu'" in text_l or "qu’" in text_l or "quoiqu" in text_l:
        for m in _SUBJ_TRIGGER_RE.finditer(text):
            trig, subj, verb = m.group(1), m.group(2), m.group(3)
            subj_l = subj.lower().replace("’", "'")
            verb_l = verb.lower()
            s_group = (
                "je" if subj_l in ("je", "j'") else
                "3sg" if subj_l in ("il", "elle", "on") else
                "3pl" if subj_l in ("ils", "elles") else
                subj_l
            )
            s_fixes = _SUBJ_IND_TO_SUBJ.get(s_group)
            if not s_fixes or verb_l not in s_fixes:
                continue
            fixed = _match_case(verb, s_fixes[verb_l])
            trig_clean = trig.strip()
            _add(
                "FR_SUBJUNCTIVE_TRIGGER",
                f"Forme attendue : « {verb} » → « {fixed} » (après « {trig_clean} »).",
                m.start(3),
                m.end(3),
                [fixed],
            )

    # 8a. Multi-token hyphenations (Ticket 13).
    for m in _MULTITOKEN_HYPHEN_RE.finditer(text):
        src = m.group(1)
        key = " ".join(src.lower().replace("’", "'").split())
        repl = _match_case(src, _MULTITOKEN_HYPHEN_MAP[key])
        _add(
            "FR_MULTITOKEN_HYPHEN",
            f"Trait d’union attendu : « {src} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    # 8b. Fixed lexical inversion `rendu compte` → `compte rendu` (skip verb forms after avoir/être).
    for m in _RENDU_COMPTE_RE.finditer(text):
        pos = m.start()
        is_verb = False
        for _ in range(3):
            pw = _prev_word(text, pos)
            if not pw:
                break
            if pw in _AUX_AVOIR_ETRE:
                is_verb = True
                break
            if pw not in _RENDU_SKIP_WORDS:
                break
            idx = text.rfind(pw, 0, pos)
            if idx < 0:
                break
            pos = idx
        if is_verb:
            continue
        src = m.group(0)
        is_plural = bool(m.group(5) or m.group(4))
        base_repl = "comptes rendus" if is_plural else "compte rendu"
        repl = _match_case(src, base_repl)
        _add(
            "FR_LEXICAL_INVERSION",
            f"Mots inversés : « {src} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
            claim_span=True,
        )

    # 8c. Non-hexagonal `fr-FR` numeric regionalisms (`septante`, `octante`, `huitante`, `nonante`).
    for m in _REGIONALISM_NUM_RE.finditer(text):
        tok = m.group(1)
        tok_l = tok.lower()
        # Avoid naive `soixante-dix-deux` inside compound numerals like `septante-deux`.
        if m.end() < len(text) and text[m.end()] == "-":
            repls: list[str] = []
        else:
            repls = [_match_case(tok, _REGIONALISM_NUM_MAP[tok_l])]
        reg_msg = (
            f"Nombre régional (hors français de France) : « {tok} » → « {repls[0]} »."
            if repls
            else f"Nombre régional (hors français de France) : « {tok} »."
        )
        _add(
            "FR_REGIONALISM_FR_FR",
            reg_msg,
            m.start(),
            m.end(),
            repls,
            claim_span=True,
        )

    # 8d. High-signal pleonasms and faulty turns (`voire même`, `au jour d'aujourd'hui`, `malgré que`, ...).
    for pat, repl_tpl in _PLEONASM_RULES:
        for m in pat.finditer(text):
            src = m.group(0)
            repl = m.expand(repl_tpl)
            if repl_tpl in ("bien que", "finalement"):
                repl = _match_case(src, repl)
            _add(
                "FR_PLEONASM",
                f"Tournure redondante ou incorrecte : « {src} » → « {repl} ».",
                m.start(),
                m.end(),
                [repl],
            )

    # 9a. Institutional conventions: capitalized ministerial domains (Ticket 14).
    for m in _MINISTERE_DOMAIN_RE.finditer(text):
        prefix, domain = m.group(1), m.group(2)
        if domain[:1].isupper():
            continue
        cap_domain = domain[:1].upper() + domain[1:]
        repl = f"{prefix}{cap_domain}"
        _add(
            "FR_MINISTERE_CASSE",
            f"Majuscule attendue sur le nom du ministère : « {m.group(0)} » → « {repl} ».",
            m.start(),
            m.end(),
            [repl],
        )

    # 9b. Formal temporal idiom: `d'ici à <année/mois>` (strict mode to avoid casual prose noise).
    if mode == "strict":
        for m in _D_ICI_TEMP_RE.finditer(text):
            lead, target = m.group(1), m.group(2)
            repl = f"{lead} à {target}"
            _add(
                "FR_D_ICI_A",
                f"Forme complète attendue : « {m.group(0)} » → « {repl} » (ajouter « à » devant la date).",
                m.start(),
                m.end(),
                [repl],
            )

    # 10. Core homophones & `-é`/`-er` confusion (Ticket 16).
    if " a " in text_l:
        for m in _A_LOCUTION_RE.finditer(text):
            prev = _prev_word(text, m.start(1))
            if prev in _A_SUBJECT_PREV:
                continue
            a_tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Accent attendu : « {a_tok} » → « {_match_case(a_tok, 'à')} ».",
                m.start(1),
                m.end(1),
                [_match_case(a_tok, "à")],
            )
        for m in _A_PREP_TRIGGER_RE.finditer(text):
            a_tok = m.group(2)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Accent attendu : « {a_tok} » → « {_match_case(a_tok, 'à')} ».",
                m.start(2),
                m.end(2),
                [_match_case(a_tok, "à")],
            )
        for m in _A_INF_TRIGGER_RE.finditer(text):
            a_tok, inf_tok = m.group(2), m.group(3)
            if inf_tok.lower() in _NON_VERB_ER_WORDS:
                continue
            if morph and not morph_traits(inf_tok, morph).is_verb:
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Accent attendu : « {a_tok} » → « {_match_case(a_tok, 'à')} » (devant « {inf_tok} »).",
                m.start(2),
                m.end(2),
                [_match_case(a_tok, "à")],
            )
    if " à" in text_l:
        for m in _SPURIOUS_A_GRAVE_RE.finditer(text):
            a_tok = m.group(2)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Pas d’accent ici : « {a_tok} » → « {_match_case(a_tok, 'a')} » (verbe « avoir »).",
                m.start(2),
                m.end(2),
                [_match_case(a_tok, "a")],
            )
    if " ou " in text_l or "'ou " in text_l or "’ou " in text_l:
        for m in _OU_TO_GRAVE_RE.finditer(text):
            ou_tok = m.group(2)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Accent attendu (lieu ou moment) : « {ou_tok} » → « {_match_case(ou_tok, 'où')} ».",
                m.start(2),
                m.end(2),
                [_match_case(ou_tok, "où")],
            )
    if "où" in text_l:
        for m in _OU_GRAVE_TO_OU_RE.finditer(text):
            ou_tok = m.group(1) or m.group(4)
            s = m.start(1) if m.group(1) else m.start(4)
            e = m.end(1) if m.group(1) else m.end(4)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Pas d’accent pour un choix : « {ou_tok} » → « {_match_case(ou_tok, 'ou')} ».",
                s,
                e,
                [_match_case(ou_tok, "ou")],
            )
    if " ce " in text_l:
        for m in _CE_TO_SE_RE.finditer(text):
            ce_tok, nxt = m.group(3), m.group(4)
            if not morph or not morph_traits(nxt, morph).is_verb:
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion devant un verbe : « {ce_tok} » → « {_match_case(ce_tok, 'se')} ».",
                m.start(3),
                m.end(3),
                [_match_case(ce_tok, "se")],
            )
    if "se " in text_l:
        for m in _SE_TO_CE_FIXED_RE.finditer(text):
            se_tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {se_tok} » → « {_match_case(se_tok, 'ce')} » (pour désigner quelque chose).",
                m.start(1),
                m.end(1),
                [_match_case(se_tok, "ce")],
            )
        for m in _SE_AFTER_PREP_RE.finditer(text):
            se_tok, nxt = m.group(2), m.group(3)
            if not morph:
                continue
            tr = morph_traits(nxt, morph)
            if tr.is_verb or tr.noun_genders != frozenset({"m"}) or tr.noun_numbers != frozenset({"s"}):
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {se_tok} » → « {_match_case(se_tok, 'ce')} » (pour désigner quelque chose).",
                m.start(2),
                m.end(2),
                [_match_case(se_tok, "ce")],
            )
    if " son" in text_l:
        for m in _SON_TO_SONT_RE.finditer(text):
            son_tok = m.group(3) or m.group(5)
            s = m.start(3) if m.group(3) else m.start(5)
            e = m.end(3) if m.group(3) else m.end(5)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {son_tok} » → « {_match_case(son_tok, 'sont')} » (verbe « être »).",
                s,
                e,
                [_match_case(son_tok, "sont")],
            )
    if "sont " in text_l:
        for m in _SONT_TO_SON_RE.finditer(text):
            sont_tok, nxt = m.group(2), m.group(3)
            if not morph:
                continue
            tr = morph_traits(nxt, morph)
            if tr.is_verb or tr.noun_numbers != frozenset({"s"}) or tr.noun_genders != frozenset({"m"}):
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {sont_tok} » → « {_match_case(sont_tok, 'son')} » "
                f"(indique la possession devant « {nxt} »).",
                m.start(2),
                m.end(2),
                [_match_case(sont_tok, "son")],
            )
    if "on " in text_l:
        for m in _ON_TO_ONT_RE.finditer(text):
            on_tok = m.group(2) or m.group(4)
            s = m.start(2) if m.group(2) else m.start(4)
            e = m.end(2) if m.group(2) else m.end(4)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {on_tok} » → « {_match_case(on_tok, 'ont')} » (verbe « avoir »).",
                s,
                e,
                [_match_case(on_tok, "ont")],
            )
    if "ont " in text_l:
        for m in _ONT_TO_ON_RE.finditer(text):
            ont_tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {ont_tok} » → « {_match_case(ont_tok, 'on')} » (sujet du verbe).",
                m.start(1),
                m.end(1),
                [_match_case(ont_tok, "on")],
            )
    if "et " in text_l or "et." in text_l or "et," in text_l:
        for m in _ET_TO_EST_RE.finditer(text):
            et_tok = m.group(2) or m.group(4)
            s = m.start(2) if m.group(2) else m.start(4)
            e = m.end(2) if m.group(2) else m.end(4)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {et_tok} » → « {_match_case(et_tok, 'est')} » (verbe « être »).",
                s,
                e,
                [_match_case(et_tok, "est")],
            )
    if " est " in text_l:
        for m in _EST_TO_ET_RE.finditer(text):
            est_tok = m.group(2) or m.group(5)
            s = m.start(2) if m.group(2) else m.start(5)
            e = m.end(2) if m.group(2) else m.end(5)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Mot de liaison attendu : « {est_tok} » → « {_match_case(est_tok, 'et')} ».",
                s,
                e,
                [_match_case(est_tok, "et")],
            )
    if " ces " in text_l:
        for m in _CES_TO_SES_RE.finditer(text):
            ces_tok = m.group(2)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {ces_tok} » → « {_match_case(ces_tok, 'ses')} » "
                "(indique la possession : les siens).",
                m.start(2),
                m.end(2),
                [_match_case(ces_tok, "ses")],
            )
    if "ses " in text_l:
        for m in _SES_TO_CES_RE.finditer(text):
            ses_tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {ses_tok} » → « {_match_case(ses_tok, 'ces')} » (pour montrer : ceux-là).",
                m.start(1),
                m.end(1),
                [_match_case(ses_tok, "ces")],
            )
    if "sa " in text_l:
        for m in _SA_TO_CA_RE.finditer(text):
            sa_tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {sa_tok} » → « {_match_case(sa_tok, 'ça')} » (au sens de « cela »).",
                m.start(1),
                m.end(1),
                [_match_case(sa_tok, "ça")],
            )
    if "ça " in text_l:
        for m in _CA_TO_SA_RE.finditer(text):
            ca_tok, nxt = m.group(1), m.group(2)
            if not morph:
                continue
            tr = morph_traits(nxt, morph)
            if tr.is_verb or tr.is_adverb or tr.noun_genders != frozenset({"f"}) or tr.noun_numbers != frozenset({"s"}):
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Confusion fréquente : « {ca_tok} » → « {_match_case(ca_tok, 'sa')} » "
                f"(indique la possession devant « {nxt} »).",
                m.start(1),
                m.end(1),
                [_match_case(ca_tok, "sa")],
            )
    if "leur " in text_l:
        for m in _LEUR_TO_LEURS_RE.finditer(text):
            leur_tok, nxt = m.group(1), m.group(2)
            prev = _prev_word(text, m.start(1))
            if prev in _CLITIC_PREV_WORDS or not morph:
                continue
            tr = morph_traits(nxt, morph)
            if (
                tr.pos != frozenset({"N"})
                or tr.noun_numbers != frozenset({"p"})
                or tr.is_invariable_number
                or not nxt.lower().endswith(("s", "x"))
            ):
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Accord au pluriel attendu : « {leur_tok} » → « {_match_case(leur_tok, 'leurs')} ».",
                m.start(1),
                m.end(1),
                [_match_case(leur_tok, "leurs")],
            )
    if "leurs " in text_l:
        for m in _LEURS_TO_LEUR_RE.finditer(text):
            leurs_tok, nxt = m.group(2), m.group(3)
            if not morph:
                continue
            tr = morph_traits(nxt, morph)
            if not tr.is_verb or tr.noun_numbers:
                continue
            _add(
                "FR_HOMOPHONE_CORE",
                f"Forme invariable devant un verbe : « {leurs_tok} » → « {_match_case(leurs_tok, 'leur')} » "
                "(sans « s »).",
                m.start(2),
                m.end(2),
                [_match_case(leurs_tok, "leur")],
            )
    if "peut" in text_l:
        for m in _PEUT_ETRE_TO_VERB_RE.finditer(text):
            tok = m.group(2)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Sans trait d’union ici : « {tok} » → « {_match_case(tok, 'peut être')} » (verbe « pouvoir être »).",
                m.start(2),
                m.end(2),
                [_match_case(tok, "peut être")],
            )
        for m in _PEUT_VERB_TO_ADV_RE.finditer(text):
            tok = m.group(1) or m.group(4)
            s = m.start(1) if m.group(1) else m.start(4)
            e = m.end(1) if m.group(1) else m.end(4)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Trait d’union attendu : « {tok} » → « {_match_case(tok, 'peut-être')} » "
                "(au sens de « probablement »).",
                s,
                e,
                [_match_case(tok, "peut-être")],
            )
    if "plutôt" in text_l or "plus tôt" in text_l:
        for m in _PLUTOT_TO_PLUS_TOT_RE.finditer(text):
            tok = m.group(2) or m.group(3)
            s = m.start(2) if m.group(2) else m.start(3)
            e = m.end(2) if m.group(2) else m.end(3)
            _add(
                "FR_HOMOPHONE_CORE",
                f"En deux mots pour parler du temps : « {tok} » → « {_match_case(tok, 'plus tôt')} ».",
                s,
                e,
                [_match_case(tok, "plus tôt")],
            )
        for m in _PLUS_TOT_TO_PLUTOT_RE.finditer(text):
            tok = m.group(1) or m.group(4)
            s = m.start(1) if m.group(1) else m.start(4)
            e = m.end(1) if m.group(1) else m.end(4)
            _add(
                "FR_HOMOPHONE_CORE",
                f"En un mot pour exprimer une préférence ou une nuance : « {tok} » → « {_match_case(tok, 'plutôt')} ».",
                s,
                e,
                [_match_case(tok, "plutôt")],
            )
    if "quel" in text_l:
        for m in _QUELQUE_TO_QUEL_QUE_RE.finditer(text):
            tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Écrire en deux mots : « {tok} » → « {_match_case(tok, 'quel que')} » (devant « {m.group(2)} »).",
                m.start(1),
                m.end(1),
                [_match_case(tok, "quel que"), _match_case(tok, "quelle que")],
            )
        for m in _QUEL_QUE_TO_QUELQUE_RE.finditer(text):
            tok = m.group(1)
            _add(
                "FR_HOMOPHONE_CORE",
                f"Écrire en un seul mot : « {tok} » → « {_match_case(tok, 'quelque')} ».",
                m.start(1),
                m.end(1),
                [_match_case(tok, "quelque")],
            )

    # 10b. `-é`/`-er` confusion after auxiliaries (`avoir`/`être`) and prepositions (`à`, `de`, `pour`, `sans`).
    if morph:
        if "er" in text_l:
            for m in _ER_WORD_RE.finditer(text):
                verb_tok = m.group(1)
                verb_l = verb_tok.lower()
                if verb_l in _NON_VERB_ER_WORDS:
                    continue
                pos_prev = m.start(1)
                aux_tok = _prev_word(text, pos_prev)
                if aux_tok in _RENDU_SKIP_WORDS or aux_tok in ("trop", "très", "tout", "peu", "beaucoup", "presque"):
                    idx = text.rfind(aux_tok, 0, pos_prev)
                    if idx < 0:
                        continue
                    pos_prev = idx
                    aux_tok = _prev_word(text, pos_prev)
                if aux_tok not in _AUX_AVOIR_ETRE or aux_tok in ("avoir", "ayant", "être"):
                    continue
                if aux_tok in ("est", "soit"):
                    idx = text.rfind(aux_tok, 0, pos_prev)
                    prev_aux = _prev_word(text, idx) if idx >= 0 else ""
                    if aux_tok == "est" and prev_aux in ("c'", "ce"):
                        continue
                    # `soit <infinitif>, soit <infinitif>` is the coordinating conjunction, not subjunctive *être*.
                    if aux_tok == "soit" and prev_aux not in (
                        "il", "elle", "on", "qui", "ce", "cela", "ça", "ne", "n'",
                    ):
                        continue
                tr_inf = morph_traits(verb_l, morph)
                if not tr_inf.is_verb:
                    continue
                cand_pp = f"{verb_l[:-2]}é"
                if cand_pp not in words or not morph_traits(cand_pp, morph).is_verb:
                    continue
                repl = _match_case(verb_tok, cand_pp)
                _add(
                    "FR_E_ER_CONFUSION",
                    f"Terminaison en -é attendue : « {verb_tok} » → « {repl} » (après « {aux_tok} »).",
                    m.start(1),
                    m.end(1),
                    [repl],
                )
        if "é" in text_l:
            for m in _PREP_PP_RE.finditer(text):
                prep_tok, tok = m.group(1), m.group(2)
                tok_l = tok.lower()
                if prep_tok.lower() == "de" and _prev_word(text, m.start(1)) in _DE_QUANT_PREV:
                    continue
                tr_pp = morph_traits(tok_l, morph)
                if tr_pp.noun_genders or not tr_pp.is_verb:
                    continue
                cand_inf = f"{tok_l[:-1]}er"
                if cand_inf in _NON_VERB_ER_WORDS:
                    continue
                if cand_inf not in words or not morph_traits(cand_inf, morph).is_verb:
                    continue
                _add(
                    "FR_E_ER_CONFUSION",
                    f"Terminaison en -er attendue : « {tok} » → « {_match_case(tok, cand_inf)} » "
                    f"(après « {prep_tok} »).",
                    m.start(2),
                    m.end(2),
                    [_match_case(tok, cand_inf)],
                )

    # 11. Document-level `tu`/`vous` consistency outside quoted segments (Ticket 18).
    has_tu_hint = any(k in text_l for k in ("tu", "te ", "toi", "ton ", "ta ", "tes ", "t'", "t’"))
    has_vous_hint = any(
        k in text_l
        for k in (
            "vous", "votre", "vos ", "veuillez", "madame", "monsieur",
            "mademoiselle", "mesdames", "messieurs", "maître",
        )
    )
    if has_tu_hint and has_vous_hint:
        if "«" in text or '"' in text or "“" in text:
            unquoted = _QUOTED_SEG_RE.sub(lambda q: " " * (q.end() - q.start()), text)
        else:
            unquoted = text
        def _not_italic_mention(hm: re.Match[str]) -> bool:
            return not (
                hm.start() > 0
                and text[hm.start() - 1] == "*"
                and hm.end() < len(text)
                and text[hm.end()] == "*"
            )

        vous_hits = [hm for hm in _VOUS_MARKER_RE.finditer(unquoted) if _not_italic_mention(hm)]
        voc_hits = list(_VOCATIVE_HONORIFIC_RE.finditer(unquoted))
        tu_hits = [hm for hm in _TU_MARKER_RE.finditer(unquoted) if _not_italic_mention(hm)]
        vous_score = len(vous_hits) + len(voc_hits)
        tu_count = len(tu_hits)
        if tu_count and ((vous_score >= 2 and tu_count < vous_score) or (voc_hits and not vous_hits)):
            for hm in tu_hits:
                _add(
                    "FR_TU_VOUS_CONSISTENCY",
                    f"Passage brusque au tutoiement : « {hm.group(0)} » alors que le texte emploie « vous ».",
                    hm.start(),
                    hm.end(),
                    [],
                )
        elif vous_hits and tu_count >= 2 and len(vous_hits) < tu_count and not voc_hits:
            for hm in vous_hits:
                _add(
                    "FR_TU_VOUS_CONSISTENCY",
                    f"Passage brusque au vouvoiement : « {hm.group(0)} » alors que le texte emploie « tu ».",
                    hm.start(),
                    hm.end(),
                    [],
                )

    # 12. Balanced parentheses/guillemets & broken Markdown emphasis punctuation (Ticket 19).
    if "(" in text or ")" in text or "«" in text or "»" in text or "*" in text:
        clean_text = (
            _INLINE_CODE_SPAN_RE.sub(lambda q: " " * (q.end() - q.start()), text)
            if "`" in text
            else text
        )
        paragraphs = [(pm.start(), pm.end(), pm.group(0)) for pm in _PARA_SPAN_RE.finditer(clean_text)]
        if "(" in clean_text or ")" in clean_text:
            for p_start, _p_end, p_txt in paragraphs:
                if "(" not in p_txt and ")" not in p_txt:
                    continue
                open_parens: list[int] = []
                for idx, ch in enumerate(p_txt):
                    if ch == "(":
                        open_parens.append(p_start + idx)
                    elif ch == ")":
                        if open_parens:
                            open_parens.pop()
                        elif not _LIST_MARKER_CLOSE_PAREN_RE.search(p_txt[:idx]):
                            pos = p_start + idx
                            _add(
                                "FR_UNBALANCED_PAREN",
                                "Parenthèse « ) » fermée sans avoir été ouverte.",
                                pos,
                                pos + 1,
                                [],
                            )
                for pos in open_parens:
                    _add(
                        "FR_UNBALANCED_PAREN",
                        "Parenthèse « ( » ouverte mais jamais refermée.",
                        pos,
                        pos + 1,
                        [],
                    )
        if "«" in clean_text or "»" in clean_text:
            in_multiline_quote = False
            for p_idx, (p_start, _p_end, p_txt) in enumerate(paragraphs):
                if "«" not in p_txt and "»" not in p_txt:
                    continue
                open_guil: list[int] = []
                for idx, ch in enumerate(p_txt):
                    if ch == "«":
                        # Inside a single paragraph, a `«` at the start of a continuation line
                        # continues the already-open multi-line quote.
                        line_prefix = p_txt[p_txt.rfind("\n", 0, idx) + 1 : idx]
                        if open_guil and "\n" in p_txt[:idx] and not line_prefix.strip():
                            continue
                        open_guil.append(p_start + idx)
                    elif ch == "»":
                        if open_guil:
                            open_guil.pop()
                        elif in_multiline_quote:
                            in_multiline_quote = False
                        else:
                            pos = p_start + idx
                            _add(
                                "FR_UNBALANCED_GUILLEMET",
                                "Guillemet « » » fermé sans avoir été ouvert.",
                                pos,
                                pos + 1,
                                [],
                            )
                if open_guil:
                    next_starts_cont = (
                        p_idx + 1 < len(paragraphs)
                        and paragraphs[p_idx + 1][2].lstrip().startswith(("«", "—", "–"))
                    )
                    if next_starts_cont:
                        in_multiline_quote = True
                    else:
                        for pos in open_guil:
                            _add(
                                "FR_UNBALANCED_GUILLEMET",
                                "Guillemet « « » ouvert mais jamais refermé.",
                                pos,
                                pos + 1,
                                [],
                            )
        if "*" in clean_text:
            for p_start, _p_end, p_txt in paragraphs:
                if "*" not in p_txt:
                    continue
                for mm in _MD_PUNCT_STAR_RE.finditer(p_txt):
                    before_stars = p_txt[: mm.start(3)].count("*")
                    after_stars = p_txt[mm.end(3) :].count("*")
                    # Valid italic sentence (`Il partit. *Tout se tut.*`) has balanced `*` before
                    # and a closing `*` after; only flag when emphasis is unbalanced/misplaced.
                    if before_stars % 2 == 0 and after_stars >= 1:
                        continue
                    punct, space, _star, ch = mm.group(1), mm.group(2), mm.group(3), mm.group(4)
                    repl = f"{punct}*{space}{ch}"
                    s = p_start + mm.start()
                    e = p_start + mm.end()
                    _add(
                        "FR_MD_EMPHASIS_PUNCT",
                        f"Astérisque d’italique mal placé après la ponctuation : « {mm.group(0)} » → « {repl} ».",
                        s,
                        e,
                        [repl],
                    )

    return matches, covered_spans
