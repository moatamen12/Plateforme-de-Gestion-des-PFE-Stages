from django.db import migrations

QUESTION = "Puis-je changer ou quitter mon groupe ?"
ANCIENNE = (
    "Oui, tant qu'aucune candidature n'est en cours d'examen et qu'aucun sujet n'est affecté. Retirez d'abord vos candidatures "
    "en cours, puis utilisez « Quitter le groupe ». Dans le parcours classique, la composition est figée à la clôture de la campagne.")


def actualiser(apps, schema_editor):
    from apps.ia.base_connaissances import ENTREES

    entree = next((e for e in ENTREES if e[1] == QUESTION), None)
    if entree:  # une réponse modifiée par l'administration reste telle quelle
        _categorie, _question, reponse, _question_ar, reponse_ar, mots_cles = entree
        apps.get_model("ia", "EntreeBaseConnaissances").objects.filter(question=QUESTION, reponse=ANCIENNE).update(
            reponse=reponse, reponse_ar=reponse_ar, mots_cles=mots_cles)


class Migration(migrations.Migration):
    """Réponse officielle de l'assistant : accepter une invitation suffit pour changer de groupe."""

    dependencies = [("ia", "0005_ajout_projet_en_cours")]

    operations = [migrations.RunPython(actualiser, migrations.RunPython.noop)]
