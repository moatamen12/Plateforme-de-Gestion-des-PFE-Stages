from django.db import migrations

# (ancienne question, nouvelle question, ancienne réponse) : une réponse modifiée par l'administration reste telle quelle
REPONSES = [
    ("Comment former un binôme ?",
     "Comment former un groupe ?",
     "Ouvrez « Mon binôme » pendant la campagne, choisissez votre parcours (classique ou Startup) puis "
     "invitez un camarade de votre filière. Le binôme est formé quand il accepte. Vous pouvez aussi rester"
     " seul."),
    ("Puis-je faire un binôme avec un étudiant d'une autre filière ?",
     "Puis-je faire un groupe avec un étudiant d'une autre filière ?",
     "Non. Les deux membres d'un binôme doivent être inscrits dans la même filière."),
    ("Puis-je changer ou quitter mon binôme ?",
     "Puis-je changer ou quitter mon groupe ?",
     "Oui, tant qu'aucune candidature n'est en cours d'examen et qu'aucun sujet n'est affecté. Retirez "
     "d'abord vos candidatures en cours, puis utilisez « Quitter le binôme ». Dans le parcours classique, "
     "la composition est figée à la clôture de la campagne."),
    ("Comment les sujets classiques sont-ils attribués ?",
     "Comment les sujets classiques sont-ils attribués ?",
     "Par ordre de mérite. Après la clôture, les binômes sont classés selon la moyenne de leurs membres, "
     "et chacun reçoit le premier de ses vœux encore disponible. Le responsable de filière vérifie puis "
     "publie les résultats."),
    ("Comment déposer un recours ?",
     "Comment déposer un recours ?",
     "Après la publication des affectations, ouvrez « Mes vœux » et expliquez votre motif. Vous avez "
     "{delai_recours_jours} jours, et un binôme ne peut déposer qu'un seul recours par campagne. Le "
     "responsable de filière vous répond sur la plateforme."),
    ("Comment se déroule la soutenance ?",
     "Comment se déroule la soutenance ?",
     "Présentez-vous en binôme quinze minutes avant l'heure indiquée dans « Ma soutenance ». Vous exposez "
     "votre travail devant le jury, puis vous répondez aux questions. Chaque membre du jury note selon une"
     " grille commune, et le jury délibère."),
]
NOUVELLE = "Peut-on faire un stage à plusieurs ?"


def actualiser(apps, schema_editor):
    from apps.ia.base_connaissances import ENTREES

    modele = apps.get_model("ia", "EntreeBaseConnaissances")
    entrees = {e[1]: e for e in ENTREES}

    def champs(question):
        categorie, _question, reponse, question_ar, reponse_ar, mots_cles = entrees[question]
        return {"categorie": categorie, "reponse": reponse, "question_ar": question_ar, "reponse_ar": reponse_ar,
                "mots_cles": mots_cles}

    for ancienne, nouvelle, reponse in REPONSES:
        if nouvelle in entrees:
            modele.objects.filter(question=ancienne, reponse=reponse).update(question=nouvelle, **champs(nouvelle))
    if NOUVELLE in entrees and modele.objects.exists() and not modele.objects.filter(question=NOUVELLE).exists():
        modele.objects.create(question=NOUVELLE, **champs(NOUVELLE))


class Migration(migrations.Migration):
    """« binôme » devient « groupe » dans les réponses officielles de l'assistant ; une réponse sur les stages en groupe."""

    dependencies = [("ia", "0003_groupes")]

    operations = [migrations.RunPython(actualiser, migrations.RunPython.noop)]
