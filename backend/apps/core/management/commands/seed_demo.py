import datetime
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import User
from apps.chart.models import Account
from apps.chart.services import init_chart_from_reference
from apps.companies.models import Company, Membership
from apps.fiscal.models import FiscalYear
from apps.fiscal.services import close_fiscal_year, create_fiscal_year
from apps.ledger.models import Journal
from apps.ledger.services import create_default_journals, save_ecriture

DEMO_PASSWORD = "Demo-Compta-2026"
D = datetime.date


class Command(BaseCommand):
    help = ("Crée des données de démonstration : 2 sociétés, exercices 2025 (clôturé) et 2026, "
            "plan comptable, tiers, journaux et écritures, utilisateurs.")

    @transaction.atomic
    def handle(self, *args, **options):
        admin, created = User.objects.get_or_create(
            username="admin", defaults={"is_superuser": True, "is_staff": True,
                                        "first_name": "Admin", "last_name": "Général"})
        if created:
            admin.set_password(DEMO_PASSWORD)
            admin.save()

        def user(username, first, last):
            u, c = User.objects.get_or_create(username=username, defaults={"first_name": first, "last_name": last})
            if c:
                u.set_password(DEMO_PASSWORD)
                u.save()
            return u

        comptable = user("comptable", "Salma", "Benali")
        lecteur = user("lecteur", "Youssef", "Alaoui")

        societes = [
            dict(raison_sociale="Société A", forme_juridique="SARL", ville="Casablanca", capital=100000,
                 ice="001234567000089", identifiant_fiscal="40123456", regime_tva=Company.TVA_MENSUELLE,
                 longueur_comptes=8, activite="Conseil et services informatiques"),
            dict(raison_sociale="Société B", forme_juridique="SARL AU", ville="Rabat", capital=50000,
                 ice="002345678000012", regime_tva=Company.TVA_TRIMESTRIELLE, longueur_comptes=0,
                 activite="Négoce"),
        ]
        for data in societes:
            company, c = Company.objects.get_or_create(raison_sociale=data["raison_sociale"], defaults=data)
            if c:
                self.build(company, admin)
            Membership.objects.get_or_create(user=comptable, company=company, defaults={"role": "comptable"})
        Membership.objects.get_or_create(user=lecteur, company=Company.objects.get(raison_sociale="Société A"),
                                         defaults={"role": "consultation"})

        self.stdout.write(self.style.SUCCESS(
            f"Démo prête. Comptes : admin / comptable / lecteur — mot de passe : {DEMO_PASSWORD}"))

    # ------------------------------------------------------------------
    def build(self, company, admin):
        init_chart_from_reference(company)
        L = company.longueur_comptes
        pad = (lambda n: n.ljust(L, "0")) if L else (lambda n: n)
        acc = lambda n: Account.objects.get(company=company, numero=pad(n))  # noqa: E731

        for numero, libelle in [("612511", "Électricité"), ("612512", "Eau"), ("61311", "Loyer"),
                                ("61451", "Téléphone"), ("61452", "Internet")]:
            Account.objects.get_or_create(company=company, numero=pad(numero), defaults={"libelle": libelle})
        tiers = {}
        for code, libelle, coll in [("C0001", "Client Atlas Distribution", "3421"),
                                    ("C0002", "Client Sahara Import", "3421"),
                                    ("F0001", "Fournisseur Lydec", "4411"),
                                    ("F0002", "Fournisseur Maroc Telecom", "4411"),
                                    ("F0003", "Fournisseur Atlas Négoce", "4411"),
                                    ("P0001", "Personnel — salaires", "4432")]:
            tiers[code] = Account.objects.create(company=company, numero=code, libelle=libelle,
                                                 type_compte=Account.AUXILIAIRE, compte_collectif=acc(coll),
                                                 lettrable=True)
        create_default_journals(company)
        J = {j.code: j for j in Journal.objects.filter(company=company)}
        for year in (2025, 2026):
            create_fiscal_year(company=company, code=str(year), user=admin,
                               date_debut=D(year, 1, 1), date_fin=D(year, 12, 31))

        def E(j, date, piece, libelle, lignes, valider=True):
            rows = []
            for numero, d, c in lignes:
                if numero in tiers:
                    rows.append({"compte_auxiliaire": tiers[numero].id, "debit": d, "credit": c})
                else:
                    rows.append({"compte": acc(numero).id, "debit": d, "credit": c})
            save_ecriture(company=company, user=admin, journal=J[j], date=date, numero_piece=piece,
                          libelle=libelle, lignes=rows, valider=valider)

        k = Decimal(1) if company.longueur_comptes else Decimal("0.4")  # Société B plus petite
        m = lambda v: (Decimal(v) * k).quantize(Decimal("0.01"))  # noqa: E731

        # ------------------------------------------------ Exercice 2025
        E("OD", D(2025, 1, 2), "OD250001", "Apport en capital", [("5141", m(100000), 0), ("1111", 0, m(100000))])
        E("BQ", D(2025, 1, 15), "BQ250001", "Achat matériel informatique",
          [("2355", m(20000), 0), ("34551", m(4000), 0), ("5141", 0, m(24000))])
        for i, (mois, client, ht) in enumerate([(3, "C0001", 80000), (6, "C0002", 120000), (10, "C0001", 100000)], 1):
            E("VE", D(2025, mois, 10), f"FV25{i:04d}", f"Facture {client}",
              [(client, m(ht * 1.2), 0), ("7124", 0, m(ht)), ("4455", 0, m(ht * 0.2))])
        E("BQ", D(2025, 4, 5), "BQ250002", "Règlement client Atlas", [("5141", m(96000), 0), ("C0001", 0, m(96000))])
        E("BQ", D(2025, 7, 15), "BQ250003", "Règlement client Sahara", [("5141", m(144000), 0), ("C0002", 0, m(144000))])
        E("AC", D(2025, 6, 30), "FA250001", "Électricité 1er semestre",
          [("612511", m(6000), 0), ("34552", m(1200), 0), ("F0001", 0, m(7200))])
        E("BQ", D(2025, 7, 10), "BQ250004", "Règlement Lydec", [("F0001", m(7200), 0), ("5141", 0, m(7200))])
        for q in range(4):
            E("BQ", D(2025, 3 * q + 1, 5), f"BQ2501{q}", f"Loyer T{q + 1}", [("61311", m(9000), 0), ("5141", 0, m(9000))])
        for s, mois in enumerate((6, 12), 1):
            E("PA", D(2025, mois, 30), f"PA25000{s}", f"Salaires semestre {s}",
              [("6171", m(60000), 0), ("6174", m(12000), 0), ("P0001", 0, m(56000)), ("4441", 0, m(16000))])
            E("BQ", D(2025, mois, 30), f"BQ2502{s}", f"Paiement salaires S{s}",
              [("P0001", m(56000), 0), ("4441", m(16000), 0), ("5141", 0, m(72000))])
        E("BQ", D(2025, 12, 31), "BQ250030", "Frais bancaires 2025", [("6147", m(600), 0), ("5141", 0, m(600))])
        E("OD", D(2025, 12, 31), "OD250002", "Dotation aux amortissements 2025", [("6193", m(4000), 0), ("2835", 0, m(4000))])
        E("OD", D(2025, 12, 31), "OD250003", "Impôt sur les sociétés 2025", [("6701", m(3000), 0), ("4453", 0, m(3000))])
        close_fiscal_year(FiscalYear.objects.get(company=company, code="2025"), user=admin)

        # ------------------------------------------------ Exercice 2026 (janvier à novembre)
        E("BQ", D(2026, 1, 20), "BQ260001", "Paiement IS 2025", [("4453", m(3000), 0), ("5141", 0, m(3000))])
        E("BQ", D(2026, 1, 25), "BQ260002", "Règlement client Atlas (solde 2025)", [("5141", m(120000), 0), ("C0001", 0, m(120000))])
        for mois in range(1, 12):
            client = "C0001" if mois % 2 else "C0002"
            ht = 12000 + 1500 * (mois % 4)
            brouillard = mois == 11
            E("VE", D(2026, mois, 8), f"FV26{mois:04d}", f"Facture {mois:02d}/2026",
              [(client, m(ht * 1.2), 0), ("7124", 0, m(ht)), ("4455", 0, m(ht * 0.2))], valider=not brouillard)
            if mois <= 9:
                E("BQ", D(2026, mois + 1, 2), f"BQ2610{mois:02d}", f"Encaissement facture {mois:02d}",
                  [("5141", m(ht * 1.2), 0), (client, 0, m(ht * 1.2))])
            E("AC", D(2026, mois, 28), f"FA26{mois:04d}", f"Électricité {mois:02d}/2026",
              [("612511", m(700), 0), ("34552", m(140), 0), ("F0001", 0, m(840))], valider=not brouillard)
            E("AC", D(2026, mois, 28), f"FT26{mois:04d}", f"Téléphone et internet {mois:02d}/2026",
              [("61452", m(500), 0), ("34552", m(100), 0), ("F0002", 0, m(600))], valider=not brouillard)
            E("BQ", D(2026, mois, 5), f"BQ2620{mois:02d}", f"Loyer {mois:02d}/2026", [("61311", m(3000), 0), ("5141", 0, m(3000))])
            if mois <= 10:
                E("PA", D(2026, mois, 28), f"PA26{mois:04d}", f"Salaires {mois:02d}/2026",
                  [("6171", m(10000), 0), ("6174", m(2000), 0), ("P0001", 0, m(9300)), ("4441", 0, m(2700))])
                E("BQ", D(2026, mois, 30 if mois != 2 else 28), f"BQ2630{mois:02d}", f"Virement salaires {mois:02d}",
                  [("P0001", m(9300), 0), ("4441", m(2700), 0), ("5141", 0, m(12000))])
        for i, (mois, ht) in enumerate([(3, 15000), (7, 22000)], 1):
            E("AC", D(2026, mois, 12), f"FM26{i:04d}", "Achat de marchandises",
              [("6111", m(ht), 0), ("34552", m(ht * 0.2), 0), ("F0003", 0, m(ht * 1.2))])
            E("VE", D(2026, mois, 20), f"FV26M{i:03d}", "Vente de marchandises",
              [("C0002", m(ht * 1.5 * 1.2), 0), ("7111", 0, m(ht * 1.5)), ("4455", 0, m(ht * 1.5 * 0.2))])
        E("BQ", D(2026, 8, 10), "BQ260040", "Règlement Atlas Négoce", [("F0003", m(44400), 0), ("5141", 0, m(44400))])
        E("CA", D(2026, 2, 3), "CA260001", "Retrait banque pour caisse", [("5161", m(2000), 0), ("5141", 0, m(2000))])
        E("CA", D(2026, 2, 14), "CA260002", "Frais de déplacement", [("6143", m(450), 0), ("5161", 0, m(450))])
        r25 = self.resultat(company, "2025")
        if r25 > 0:
            reserve = (r25 * Decimal("0.05")).quantize(Decimal("0.01"))
            E("OD", D(2026, 6, 30), "OD260001", "Affectation du résultat 2025 (AGO)",
              [("1181", r25, 0), ("1140", 0, reserve), ("1161", 0, r25 - reserve)])

    @staticmethod
    def resultat(company, code):
        from apps.ledger.cloture import resultat_exercice
        return resultat_exercice(FiscalYear.objects.get(company=company, code=code))
