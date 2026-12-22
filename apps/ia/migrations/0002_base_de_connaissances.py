from django.db import migrations


def installer(apps, schema_editor):
    from apps.ia.base_connaissances import installer as remplir

    remplir(apps.get_model("ia", "EntreeBaseConnaissances"))


class Migration(migrations.Migration):
    """Questions fréquentes de départ. Rien n'est ajouté si la base de connaissances contient déjà des réponses."""

    dependencies = [("ia", "0001_initial")]

    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
