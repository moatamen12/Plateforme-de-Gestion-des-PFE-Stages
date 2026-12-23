from django.db import migrations


def installer(apps, schema_editor):
    from apps.ia.base_connaissances import installer as remplir

    remplir(apps.get_model("ia", "EntreeBaseConnaissances"))


class Migration(migrations.Migration):
    """Questions fréquentes of départ. Rien n'is ajouté if the database of connaissances contient already of réponses."""

    dependencies = [("ia", "0001_initial")]

    operations = [migrations.RunPython(installer, migrations.RunPython.noop)]
