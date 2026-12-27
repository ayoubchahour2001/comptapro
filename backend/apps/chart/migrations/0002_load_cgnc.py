from django.db import migrations


def load(apps, schema_editor):
    from apps.chart.data.cgnc import COLLECTIFS, COMPTES, LETTRABLES

    ReferenceAccount = apps.get_model("chart", "ReferenceAccount")
    for numero, libelle in COMPTES:
        ReferenceAccount.objects.update_or_create(numero=numero, defaults={
            "libelle": libelle, "classe": numero[0], "est_imputable": len(numero) >= 4,
            "type_collectif": COLLECTIFS.get(numero, ""), "lettrable": numero in LETTRABLES,
        })


class Migration(migrations.Migration):
    dependencies = [("chart", "0001_initial")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
