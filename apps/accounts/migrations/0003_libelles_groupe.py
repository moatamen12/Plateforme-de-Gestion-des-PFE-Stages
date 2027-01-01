from django.db import migrations

LIBELLES = {  # code : (ancienne description, nouvelle description)
    "candidature.deposer": ("Former un binôme, postuler et proposer une idée Startup",
                            "Former un groupe, postuler et proposer une idée Startup"),
    "formation.gerer": ("Planifier les formations Startup et inscrire les binômes",
                        "Planifier les formations Startup et inscrire les groupes"),
}


def renommer(apps, schema_editor):
    Permission = apps.get_model("accounts", "Permission")
    for code, (ancienne, nouvelle) in LIBELLES.items():
        Permission.objects.filter(code=code, description=ancienne).update(description=nouvelle)


class Migration(migrations.Migration):
    """« binôme » devient « groupe » : le nombre d'étudiants est réglable."""

    dependencies = [("accounts", "0002_libelles_accentues")]

    operations = [migrations.RunPython(renommer, migrations.RunPython.noop)]
