from django.db import migrations

DEFAULT = [("VE", "Ventes", "vente"), ("AC", "Achats", "achat"), ("BQ", "Banque", "banque"),
           ("CA", "Caisse", "caisse"), ("OD", "Opérations diverses", "od"), ("PA", "Paie", "paie"),
           ("IM", "Importations", "import"), ("AN", "À-nouveaux", "anouveaux")]


def create(apps, schema_editor):
    Company = apps.get_model("companies", "Company")
    Journal = apps.get_model("ledger", "Journal")
    Account = apps.get_model("chart", "Account")
    for company in Company.objects.all():
        L = company.longueur_comptes
        pad = (lambda n: n.ljust(L, "0")) if L else (lambda n: n)
        tresor = {"banque": Account.objects.filter(company=company, numero=pad("5141")).first(),
                  "caisse": Account.objects.filter(company=company, numero=pad("5161")).first()}
        for code, libelle, t in DEFAULT:
            Journal.objects.get_or_create(company=company, code=code, defaults={
                "libelle": libelle, "type_journal": t, "compte_contrepartie": tresor.get(t)})


class Migration(migrations.Migration):
    dependencies = [("ledger", "0001_initial"), ("companies", "0001_initial"), ("chart", "0002_load_cgnc")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
