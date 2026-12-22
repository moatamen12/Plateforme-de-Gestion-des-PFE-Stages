"""Texte et similarité : ce qui rend la recherche locale utilisable en français et en arabe."""

from apps.ia.texte import masquer_donnees_personnelles, mots, phrases
from apps.ia.vectorielle import AdaptateurBaseVectorielle


def test_mots_comparables_malgre_accents_pluriels_et_ligatures():
    assert mots("Les vœux des étudiants") == mots("voeu etudiant")
    assert mots("المناقشات") == mots("مناقشات")
    assert mots("C++ et C#") == ["c++", "c#"]
    assert mots("comment est-ce que je peux") == []


def test_similarite_classe_le_plus_proche_en_premier():
    base = AdaptateurBaseVectorielle([
        ("fraude", "Détection de fraude bancaire par apprentissage automatique"),
        ("stock", "Application de gestion des stocks pour PME"),
    ])
    resultats = base.rechercher_similaires(base.vectoriser("fraudes bancaires"))
    assert [cle for cle, _s in resultats] == ["fraude"] and 0 < resultats[0][1] <= 1
    assert base.rechercher_similaires(base.vectoriser("astronomie")) == []


def test_donnees_personnelles_masquees():
    texte = masquer_donnees_personnelles(
        "Je suis Lina Haddad (lina.haddad@univ.dz), 0550 12 34 56, matricule 20213345. Rapport 2026, 15/06/2027.",
        ["Lina Haddad"])
    for secret in ("Lina", "Haddad", "univ.dz", "0550", "20213345"):
        assert secret not in texte
    assert "2026" in texte and "15/06/2027" in texte  # une année et une date restent lisibles


def test_phrases_d_un_pdf_coupe_a_chaque_ligne():
    assert phrases("Le projet vise la ges-\ntion des stages.\nIl est utile.") == [
        "Le projet vise la gestion des stages.", "Il est utile."]
