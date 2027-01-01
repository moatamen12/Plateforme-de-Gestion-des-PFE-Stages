from django.db import migrations

NOUVELLE = "Peut-on ajouter un étudiant à un projet déjà accepté ?"


def ajouter(apps, schema_editor):
    from apps.ia.base_connaissances import ENTREES

    modele = apps.get_model("ia", "EntreeBaseConnaissances")
    entree = next((e for e in ENTREES if e[1] == NOUVELLE), None)
    if entree and modele.objects.exists() and not modele.objects.filter(question=NOUVELLE).exists():
        categorie, question, reponse, question_ar, reponse_ar, mots_cles = entree
        modele.objects.create(categorie=categorie, question=question, reponse=reponse, question_ar=question_ar,
                              reponse_ar=reponse_ar, mots_cles=mots_cles)


class Migration(migrations.Migration):
    """Réponse officielle de l'assistant sur l'arrivée d'un étudiant dans un projet en cours."""

    dependencies = [("ia", "0004_reponses_groupe")]

    operations = [migrations.RunPython(ajouter, migrations.RunPython.noop)]
