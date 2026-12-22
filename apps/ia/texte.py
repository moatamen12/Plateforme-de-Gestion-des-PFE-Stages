"""Outils de texte communs aux stratégies : normalisation, mots utiles, phrases, données personnelles."""

import re
import unicodedata

_MOT = re.compile(r"[^\W_]+(?:[+#]+)?")
_ARABE = re.compile(r"[\u0600-\u06FF]")

_VIDES_FR = """
a afin ai aient ainsi alors après as au aucun aucune aussi autre autres aux avait avant avec avez avoir avons beaucoup
bien c ça car ce ceci cela celle celles celui cependant ces cet cette ceux chaque chez ci comme comment d dans de depuis
des donc dont du e elle elles en encore entre es est et étaient était étant été être eu eux faire fait faut fois font il
ils j je jusqu l la là laquelle le lequel les lesquelles lesquels leur leurs lors lorsque lui m ma mais me même mêmes mes
moi moins mon n ne ni nos notre nous on ont ou où par parce pas pendant peu peut peuvent peux plus plusieurs pour
pourquoi puis qu quand que quel quelle quelles quels qui quoi s sa sans se sera seront ses si soit son sont sous suis
sur t ta te tel telle telles tels tes toi ton tous tout toute toutes très tu un une vers voici voir vos votre vous y ai
dois doit peut-on puis-je est-ce vais va vas veux veut voudrais voudrait aimerais souhaite savoir svp stp combien voit
"""
_VIDES_EN = """
a about an and are as at be been by can do does for from had has have how i if in into is it its my of on or our should
that the their there these they this to was we were what when where which who will with you your
"""
_VIDES_AR = """
في من على إلى الى عن مع هذا هذه ذلك تلك التي الذي هل ما ماذا متى كيف أين اين كم أو او و ثم قد لقد كان كانت يكون هو هي هم نحن
انا أنا أنت انت أن ان إن لا لم لن كل بعض عند عندما إذا اذا حتى بين أي اي بعد قبل لي لك له لها يمكن يمكنني
"""


def _sans_accents(texte):
    texte = texte.replace("œ", "oe").replace("Œ", "oe")
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


def normaliser(mot):
    """« Étudiants » → « etudiant », « المناقشات » → « مناقشات » : formes comparables d'un même mot."""
    mot = _sans_accents(mot.lower())
    if _ARABE.search(mot):
        mot = mot.replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
        for prefixe in ("وال", "بال", "لل", "ال"):
            if mot.startswith(prefixe) and len(mot) - len(prefixe) >= 3:
                return mot[len(prefixe):]
        return mot
    if len(mot) > 4 and mot.endswith("aux"):
        return mot[:-3] + "al"
    if len(mot) > 3 and mot[-1] in "sx" and not mot.endswith("ss"):
        mot = mot[:-1]
    if len(mot) > 4 and mot.endswith("ee"):  # déposée / déposé
        mot = mot[:-1]
    return mot


MOTS_VIDES = frozenset(normaliser(m) for m in f"{_VIDES_FR} {_VIDES_EN} {_VIDES_AR}".split()) | frozenset(
    _sans_accents(m.lower()) for m in f"{_VIDES_FR} {_VIDES_EN}".split())

# Mots présents dans presque tous les sujets : ils ne disent rien de leur ressemblance.
MOTS_BANALS_SUJETS = frozenset(normaliser(m) for m in """
application applications plateforme système outil solution projet pfe mémoire conception réalisation développement
développer concevoir réaliser mise place oeuvre œuvre basé basée utilisant permettant permettre permet web mobile
étudiant étudiants université faculté gestion gérer nouveau nouvelle utilisateur utilisateurs données
""".split())


def mots(texte, a_ignorer=frozenset()):
    """Mots utiles d'un texte, normalisés et dans l'ordre."""
    resultat = []
    for brut in _MOT.findall(texte or ""):
        minuscule = _sans_accents(brut.lower())
        if minuscule in MOTS_VIDES:
            continue
        mot = normaliser(brut)
        if (len(mot) < 2 and "+" not in brut and "#" not in brut) or mot in MOTS_VIDES or mot in a_ignorer:
            continue
        resultat.append(mot)
    return resultat


def est_arabe(texte):
    lettres = [c for c in texte or "" if c.isalpha()]
    return bool(lettres) and sum(1 for c in lettres if _ARABE.match(c)) > len(lettres) / 2


def recoller_lignes(texte):
    """Un PDF coupe les phrases à chaque ligne : recolle les mots césurés et les lignes d'un même paragraphe."""
    texte = (texte or "").replace("\r", "\n").replace("\u00ad", "")
    texte = re.sub(r"(\w)-\n(\w)", r"\1\2", texte)
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\n\s*\n+", "\n\n", texte)
    return re.sub(r"(?<!\n)\n(?!\n)", " ", texte).strip()


def phrases(texte):
    morceaux = []
    for paragraphe in recoller_lignes(texte).split("\n\n"):
        morceaux += re.split(r"(?<=[.!?؟…])\s+(?=[\"«(]?[A-ZÀ-ÖØ-Þ0-9\u0600-\u06FF])", paragraphe)
    return [p.strip() for p in morceaux if p.strip()]


# --- Données personnelles ------------------------------------------------------------

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMERO = re.compile(r"(?<![\w/])\+?\d(?:[ .-]?\d){7,}(?![\w/])")


def masquer_donnees_personnelles(texte, noms=()):
    """Retire emails, numéros longs (téléphone, matricule, compte) et noms connus avant un envoi à un service externe."""
    texte = _EMAIL.sub("[email]", texte or "")
    texte = _NUMERO.sub("[numéro]", texte)
    parties = {p for nom in noms for p in re.split(r"[\s-]+", nom or "") if len(p) >= 3}
    if parties:
        motif = "|".join(re.escape(p) for p in sorted(parties, key=len, reverse=True))
        texte = re.sub(rf"(?<!\w)(?:{motif})(?!\w)", "[nom]", texte, flags=re.IGNORECASE)
        texte = re.sub(r"\[nom\](?:[\s-]+\[nom\])+", "[nom]", texte)
    return texte
