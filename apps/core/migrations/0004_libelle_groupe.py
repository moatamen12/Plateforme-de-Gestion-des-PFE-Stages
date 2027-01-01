from django.db import migrations


def renommer(apps, schema_editor):
    apps.get_model("core", "ParametrePlateforme").objects.filter(
        cle="nb_max_voeux", description="Nombre maximal de vœux classés par binôme (PFE classique)",
    ).update(description="Nombre maximal de vœux classés par groupe (PFE classique)")


class Migration(migrations.Migration):
    """« binôme » devient « groupe » : le nombre d'étudiants est réglable."""

    dependencies = [("core", "0003_signature")]

    operations = [migrations.RunPython(renommer, migrations.RunPython.noop)]
