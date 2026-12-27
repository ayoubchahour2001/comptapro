"""
Tests de recette — journaux, saisie, import/export, balance, grand livre, clôture,
bilan et CPC (critères §31 du cahier des charges).
"""
import datetime
import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.chart.models import Account
from apps.companies.models import Company, Membership
from apps.fiscal.models import FiscalYear
from apps.ledger.models import Ecriture, Journal

PWD = "Mot-De-Passe-Solide-42"


class Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password=PWD)
        self.compta = User.objects.create_user("compta", password=PWD)
        c = APIClient()
        c.force_authenticate(self.admin)
        r = c.post("/api/companies/", {"raison_sociale": "Société A", "premier_exercice": 2026,
                                       "longueur_comptes": 8, "identifiant_fiscal": "1234567"}, format="json")
        self.co = Company.objects.get(pk=r.data["id"])
        r = c.post("/api/companies/", {"raison_sociale": "Société B", "premier_exercice": 2026,
                                       "identifiant_fiscal": "7654321"}, format="json")
        self.co_b = Company.objects.get(pk=r.data["id"])
        Membership.objects.create(user=self.compta, company=self.co, role="comptable")
        self.fy = FiscalYear.objects.get(company=self.co, code="2026")
        self.api = self.client_for(self.admin, self.co)
        self.J = {j.code: j for j in Journal.objects.filter(company=self.co)}
        self.client_c = Account.objects.create(company=self.co, numero="C0001", libelle="Client A",
                                               type_compte="auxiliaire", compte_collectif=self.acc("3421"))
        self.fourn = Account.objects.create(company=self.co, numero="F0001", libelle="Fournisseur A",
                                            type_compte="auxiliaire", compte_collectif=self.acc("4411"))

    def client_for(self, user, company):
        c = APIClient()
        c.force_authenticate(user)
        c.credentials(HTTP_X_COMPANY_ID=str(company.pk))
        return c

    def acc(self, n):
        return Account.objects.get(company=self.co, numero=n.ljust(8, "0"))

    def ecriture(self, journal, date, piece, lignes, valider=True, client=None):
        body = {"journal": self.J[journal].id, "date": date, "numero_piece": piece, "libelle": piece,
                "valider": valider, "lignes": lignes}
        return (client or self.api).post("/api/ecritures/", body, format="json")

    def L(self, numero, d=0, c=0, aux=None):
        row = {"debit": str(d), "credit": str(c)}
        if aux is not None:
            row["compte_auxiliaire"] = aux.id
        if numero:
            row["compte"] = self.acc(numero).id
        return row

    def vente(self, date, piece, ht, valider=True):
        return self.ecriture("VE", date, piece, [
            self.L(None, d=ht * Decimal("1.2"), aux=self.client_c),
            self.L("7124", c=ht), self.L("4455", c=ht * Decimal("0.2"))], valider)


class JournauxTests(Base):
    def test_journaux_par_defaut(self):
        self.assertEqual(sorted(self.J), ["AC", "AN", "BQ", "CA", "IM", "OD", "PA", "VE"])
        self.assertEqual(self.J["BQ"].compte_contrepartie.numero, "51410000")
        self.assertTrue(Journal.objects.filter(company=self.co_b, code="VE").exists())

    def test_creer_modifier_journal(self):
        r = self.api.post("/api/journals/", {"code": "bq2", "libelle": "Banque Populaire", "type_journal": "banque"},
                          format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["code"], "BQ2")
        r = self.api.patch(f"/api/journals/{r.data['id']}/", {"code": "BP", "libelle": "BP Casa"}, format="json")
        self.assertEqual(r.data["code"], "BP")
        self.assertEqual(self.api.post("/api/journals/", {"code": "VE", "libelle": "x"}, format="json").status_code, 400)
        # le comptable ne gère pas les journaux
        c = self.client_for(self.compta, self.co)
        self.assertEqual(c.post("/api/journals/", {"code": "X1", "libelle": "x"}, format="json").status_code, 403)
        self.assertEqual(c.get("/api/journals/").status_code, 200)


class SaisieTests(Base):
    def test_ecriture_equilibree(self):
        r = self.vente("2026-06-05", "FV001", Decimal("10000"))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["total"], "12000.00")
        self.assertEqual(r.data["lignes"][0]["compte_numero"], "34210000")  # collectif déduit du tiers
        self.assertEqual(r.data["statut"], "validee")

    def test_controles(self):
        cases = {
            "desequilibre": [self.L("6111", d=100), self.L("5141", c=90)],
            "une_ligne": [self.L("6111", d=100)],
            "debit_et_credit": [self.L("6111", d=100, c=100), self.L("5141", c=0)],
            "collectif_sans_tiers": [self.L("3421", d=100), self.L("7124", c=100)],
            "negatif": [self.L("6111", d=-100), self.L("5141", c=-100)],
        }
        for name, lignes in cases.items():
            r = self.ecriture("OD", "2026-03-01", name, lignes)
            self.assertEqual(r.status_code, 400, name)
            self.assertIn("lignes", r.data, name)
        # date hors exercice
        r = self.ecriture("OD", "2030-01-01", "X", [self.L("6111", d=1), self.L("5141", c=1)])
        self.assertIn("date", r.data)
        # compte d'une autre société
        autre = Account.objects.filter(company=self.co_b).first()
        r = self.ecriture("OD", "2026-03-01", "X", [{"compte": autre.id, "debit": 1}, self.L("5141", c=1)])
        self.assertEqual(r.status_code, 400)

    def test_brouillard_validation_et_verrou(self):
        r = self.vente("2026-02-01", "FV010", Decimal("100"), valider=False)
        eid = r.data["id"]
        self.assertEqual(r.data["statut"], "brouillard")
        # modification d'un brouillard
        body = {"journal": self.J["VE"].id, "date": "2026-02-02", "numero_piece": "FV010", "lignes": [
            self.L(None, d=240, aux=self.client_c), self.L("7124", c=200), self.L("4455", c=40)]}
        r = self.api.put(f"/api/ecritures/{eid}/", body, format="json")
        self.assertEqual(r.data["total"], "240.00")
        # le comptable ne peut pas valider
        c = self.client_for(self.compta, self.co)
        self.assertEqual(c.post("/api/ecritures/valider/", {"ids": [eid]}, format="json").status_code, 403)
        self.assertEqual(self.api.post("/api/ecritures/valider/", {"ids": [eid]}, format="json").data["validees"], 1)
        # écriture validée : ni modifiable ni supprimable
        self.assertEqual(self.api.put(f"/api/ecritures/{eid}/", body, format="json").status_code, 400)
        self.assertEqual(self.api.delete(f"/api/ecritures/{eid}/").status_code, 400)
        # extourne
        r = self.api.post(f"/api/ecritures/{eid}/extourner/", {"date": "2026-02-28"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["statut"], "brouillard")
        self.assertEqual(Decimal(r.data["lignes"][0]["credit"]), Decimal("240"))
        self.assertTrue(AuditLog.objects.filter(action="ecriture.extourne").exists())

    def test_comptable_saisit_brouillard_mais_pas_valide(self):
        c = self.client_for(self.compta, self.co)
        r = self.vente("2026-02-01", "FV011", Decimal("100"), valider=False, )
        r = self.ecriture("VE", "2026-02-01", "FV012", [self.L(None, d=120, aux=self.client_c),
                                                       self.L("7124", c=100), self.L("4455", c=20)],
                          valider=False, client=c)
        self.assertEqual(r.status_code, 201)
        r = self.ecriture("VE", "2026-02-01", "FV013", [self.L(None, d=120, aux=self.client_c),
                                                       self.L("7124", c=100), self.L("4455", c=20)],
                          valider=True, client=c)
        self.assertEqual(r.status_code, 400)

    def test_doublon_signale(self):
        self.vente("2026-02-01", "FV020", Decimal("100"))
        r = self.vente("2026-02-03", "FV020", Decimal("100"))
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data["avertissements"])

    def test_recherche_par_montant_date_et_isolation(self):
        self.vente("2026-04-10", "FV030", Decimal("1250"))
        r = self.api.get("/api/lignes/", {"montant": "1 500,00", "date_debut": "2026-04-01", "date_fin": "2026-04-30"})
        self.assertEqual(r.data["count"], 1)
        self.assertEqual(r.data["results"][0]["numero_piece"], "FV030")
        r = self.api.get("/api/lignes/", {"montant": "1250"})
        self.assertEqual(r.data["count"], 1)
        b = self.client_for(self.admin, self.co_b)
        self.assertEqual(b.get("/api/lignes/").data["count"], 0)
        self.assertEqual(b.get(f"/api/ecritures/{Ecriture.objects.first().pk}/").status_code, 404)

    def test_prochaine_piece(self):
        self.vente("2026-01-10", "FV260041", Decimal("1"))
        r = self.api.get("/api/ecritures/prochaine-piece/", {"journal": self.J["VE"].id, "date": "2026-01-11"})
        self.assertEqual(r.data["numero_piece"], "FV260042")


class ImportExportTests(Base):
    def xlsx(self, rows, headers=("Date", "Pièce", "Compte", "Auxiliaire", "Libellé", "Débit", "Crédit")):
        wb = Workbook()
        ws = wb.active
        ws.append(list(headers))
        for r in rows:
            ws.append(list(r))
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("ventes.xlsx", buf.getvalue())

    def test_preview_detecte_les_erreurs_par_ligne(self):
        f = self.xlsx([
            ("05/06/2026", "FV001", "342100", "C0001", "Client A", "12 000,00", None),   # 6 chiffres complétés
            ("05/06/2026", "FV001", "711100", None, "Vente", None, "10000"),
            ("05/06/2026", "FV001", "445500", None, "TVA", None, "2000"),
            (None, None, None, None, None, None, None),                                   # ligne vide
            ("31/02/2026", "FV002", "99999999", None, "x", "abc", None),                  # erreurs
            ("10/06/2026", "FV002", "61110000", None, "x", "50", None),
        ])
        r = self.api.post("/api/imports/preview/", {"fichier": f, "journal": self.J["VE"].id}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        lignes = {l["ligne"]: l for l in r.data["lignes"]}
        self.assertEqual(lignes[2]["erreurs"], [])
        self.assertEqual(lignes[2]["compte_resolu"], "34210000")
        self.assertTrue(any("date incorrecte" in e for e in lignes[6]["erreurs"]))
        self.assertTrue(any("inexistant" in e for e in lignes[6]["erreurs"]))
        self.assertTrue(any("montant invalide" in e for e in lignes[6]["erreurs"]))
        self.assertTrue(any("déséquilibrée" in e for e in lignes[7]["erreurs"]))
        self.assertIn("1 ligne(s) vide(s) ignorée(s).", r.data["infos"])
        # import refusé tant qu'il reste des erreurs
        f.seek(0)
        r = self.api.post("/api/imports/commit/", {"fichier": f, "journal": self.J["VE"].id}, format="multipart")
        self.assertEqual(r.status_code, 400)
        # exclusion des lignes fautives puis import
        f.seek(0)
        r = self.api.post("/api/imports/commit/", {"fichier": f, "journal": self.J["VE"].id, "exclure": "6,7"},
                          format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["ecritures_creees"], 1)
        e = Ecriture.objects.get(company=self.co, numero_piece="FV001")
        self.assertEqual((e.source, e.statut, e.total), ("import", "brouillard", Decimal("12000")))

    def test_colonnes_manquantes_et_journal_different(self):
        f = self.xlsx([("05/06/2026", "FV001", "61110000")], headers=("Date", "Pièce", "Compte"))
        r = self.api.post("/api/imports/preview/", {"fichier": f, "journal": self.J["VE"].id}, format="multipart")
        self.assertEqual(r.data["colonnes_manquantes"], ["Débit", "Crédit"])
        f = self.xlsx([("05/06/2026", "A1", "61110000", "AC", 10, None), ("05/06/2026", "A1", "51410000", "AC", None, 10)],
                      headers=("Date", "Pièce", "Compte", "Journal", "Débit", "Crédit"))
        r = self.api.post("/api/imports/preview/", {"fichier": f, "journal": self.J["VE"].id}, format="multipart")
        self.assertTrue(any("différent du journal choisi" in e for e in r.data["lignes"][0]["erreurs"]))

    def test_export_puis_reimport(self):
        self.vente("2026-06-05", "FV100", Decimal("1000"))
        self.vente("2026-06-15", "FV101", Decimal("2000"))
        r = self.api.get("/api/exports/ecritures/", {"journal": self.J["VE"].id, "date_debut": "2026-06-01",
                                                     "date_fin": "2026-06-30"})
        self.assertEqual(r.status_code, 200)
        self.assertIn('filename="VE_2026_06.xlsx"', r["Content-Disposition"])
        ws = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(ws.max_row, 7)
        Ecriture.objects.filter(company=self.co).delete()
        r = self.api.post("/api/imports/commit/", {"fichier": SimpleUploadedFile("VE.xlsx", r.content),
                                                   "journal": self.J["VE"].id, "valider": "1"}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Ecriture.objects.filter(company=self.co, statut="validee").count(), 2)

    def test_csv(self):
        csv = "Date;Pièce;Compte;Débit;Crédit\n01/03/2026;OD1;61470000;12,50;\n01/03/2026;OD1;51410000;;12,50\n"
        f = SimpleUploadedFile("od.csv", csv.encode("cp1252"))
        r = self.api.post("/api/imports/preview/", {"fichier": f, "journal": self.J["OD"].id}, format="multipart")
        self.assertEqual(r.data["nb_erreurs"], 0, r.data)
        self.assertEqual(r.data["total_debit"], "12.50")


class EtatsTests(Base):
    def setUp(self):
        super().setUp()
        self.ecriture("OD", "2026-01-02", "OD1", [self.L("5141", d=100000), self.L("1111", c=100000)])
        self.vente("2026-02-10", "FV1", Decimal("50000"))
        self.ecriture("BQ", "2026-03-05", "BQ1", [self.L("5141", d=30000), self.L(None, c=30000, aux=self.client_c)])
        self.ecriture("AC", "2026-03-20", "FA1", [self.L("6111", d=20000), self.L("34552", d=4000),
                                                  self.L(None, c=24000, aux=self.fourn)])
        self.ecriture("OD", "2026-12-31", "OD2", [self.L("6193", d=2000), self.L("2835", c=2000)])
        self.ecriture("OD", "2026-06-01", "OD3", [self.L("2355", d=10000), self.L("5141", c=10000)])

    def test_balance_generale(self):
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id})
        t = r.data["totaux"]
        self.assertTrue(r.data["equilibree"])
        self.assertEqual(t["debit"], t["credit"])
        rows = {l["numero"]: l for l in r.data["lignes"]}
        self.assertEqual(rows["51410000"]["solde_debiteur"], Decimal("120000"))
        self.assertEqual(rows["34210000"]["solde_debiteur"], Decimal("30000"))
        self.assertEqual(rows["71240000"]["solde_crediteur"], Decimal("50000"))
        # période
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id, "date_fin": "2026-01-31"})
        self.assertEqual([l["numero"] for l in r.data["lignes"]], ["11110000", "51410000"])
        # classe
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id, "classe": "6"})
        self.assertEqual(r.data["totaux"]["solde_debiteur"], Decimal("22000"))

    def test_balance_auxiliaire_et_exports(self):
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id, "type": "auxiliaire"})
        rows = {l["numero"]: l for l in r.data["lignes"]}
        self.assertEqual(rows["C0001"]["solde_debiteur"], Decimal("30000"))
        self.assertEqual(rows["F0001"]["solde_crediteur"], Decimal("24000"))
        for etat in ("balance", "grand-livre", "bilan", "cpc"):
            for fmt, ctype in (("pdf", "application/pdf"), ("xlsx", "spreadsheetml")):
                r = self.api.get(f"/api/etats/{etat}/", {"fiscal_year": self.fy.id, "export": fmt})
                self.assertEqual(r.status_code, 200, f"{etat} {fmt}")
                self.assertIn(ctype, r["Content-Type"])

    def test_grand_livre_solde_progressif_et_report(self):
        r = self.api.get("/api/etats/grand-livre/", {"fiscal_year": self.fy.id, "compte_debut": "5141",
                                                     "compte_fin": "5141"})
        g = r.data["comptes"][0]
        self.assertEqual([l["solde"] for l in g["lignes"]], [Decimal("100000"), Decimal("130000"), Decimal("120000")])
        r = self.api.get("/api/etats/grand-livre/", {"fiscal_year": self.fy.id, "compte_debut": "5141",
                                                     "compte_fin": "5141", "date_debut": "2026-03-01"})
        g = r.data["comptes"][0]
        self.assertEqual(g["report_debit"], Decimal("100000"))
        self.assertEqual(g["solde_final"], Decimal("120000"))

    def test_bilan_et_cpc(self):
        cpc = self.api.get("/api/etats/cpc/", {"fiscal_year": self.fy.id}).data
        self.assertEqual(cpc["resultat_net"], Decimal("28000"))  # 50 000 − 20 000 − 2 000
        expl = next(r for r in cpc["resultats"] if r["code"] == "III")
        self.assertEqual(expl["montant"], Decimal("28000"))
        bilan = self.api.get("/api/etats/bilan/", {"fiscal_year": self.fy.id}).data
        self.assertTrue(bilan["equilibre"])
        self.assertEqual(bilan["total_actif"]["net"], bilan["total_passif"])
        corp = bilan["actif"][0]["lignes"][2]
        self.assertEqual((corp["brut"], corp["amort"], corp["net"]), (Decimal("10000"), Decimal("2000"), Decimal("8000")))
        res = next(l for g in bilan["passif"] for l in g["lignes"] if l["code"] == "A8")
        self.assertEqual(res["montant"], cpc["resultat_net"])
        self.assertEqual(bilan["non_affectes"], [])

    def test_etats_isoles_et_reserves(self):
        b = self.client_for(self.admin, self.co_b)
        fy_b = FiscalYear.objects.get(company=self.co_b)
        self.assertEqual(b.get("/api/etats/balance/", {"fiscal_year": fy_b.id}).data["lignes"], [])
        self.assertEqual(b.get("/api/etats/balance/", {"fiscal_year": self.fy.id}).status_code, 400)
        u = User.objects.create_user("aucun", password=PWD)
        m = Membership.objects.create(user=u, company=self.co, role="consultation", revoked_permissions=["etats.consulter"])
        self.assertEqual(self.client_for(u, self.co).get("/api/etats/balance/", {"fiscal_year": self.fy.id}).status_code, 403)


class ClotureTests(EtatsTests):
    def test_cloture_refusee_avec_brouillard(self):
        self.vente("2026-05-05", "FV9", Decimal("10"), valider=False)
        r = self.api.post(f"/api/fiscal-years/{self.fy.id}/cloturer/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("brouillard", str(r.data))

    def test_cloture_genere_les_a_nouveaux(self):
        bilan_n = self.api.get("/api/etats/bilan/", {"fiscal_year": self.fy.id}).data
        r = self.api.post(f"/api/fiscal-years/{self.fy.id}/cloturer/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["anouveaux"]["exercice"], "2027")
        fy27 = FiscalYear.objects.get(company=self.co, code="2027")
        an = Ecriture.objects.get(fiscal_year=fy27, source="anouveaux")
        self.assertEqual((an.date, an.statut, an.journal.code), (datetime.date(2027, 1, 1), "validee", "AN"))
        # pas de comptes de gestion dans les à-nouveaux ; résultat porté en 1181
        nums = {l.compte.numero: l for l in an.lignes.all()}
        self.assertFalse(any(n[0] in "67" for n in nums))
        self.assertEqual(nums["11810000"].credit, Decimal("28000"))
        # le détail par tiers est conservé
        self.assertTrue(an.lignes.filter(compte_auxiliaire=self.client_c, debit=30000).exists())
        # bilan d'ouverture N+1 = bilan de clôture N (total)
        bilan_n1 = self.api.get("/api/etats/bilan/", {"fiscal_year": fy27.id}).data
        self.assertEqual(bilan_n1["total_actif"]["net"], bilan_n["total_actif"]["net"])
        self.assertEqual(bilan_n1["total_actif"]["net_n1"], bilan_n["total_actif"]["net"])
        self.assertTrue(bilan_n1["equilibre"])
        # écriture dans l'exercice clôturé refusée
        r = self.vente("2026-07-01", "FV99", Decimal("10"))
        self.assertIn("clôturé", str(r.data))
        # réouverture : les à-nouveaux sont supprimés puis recréés à la clôture suivante
        r = self.api.post(f"/api/fiscal-years/{self.fy.id}/rouvrir/", {"motif": "Correction facture oubliée"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Ecriture.objects.filter(fiscal_year=fy27, source="anouveaux").exists())
        self.vente("2026-07-01", "FV99", Decimal("1000"))
        self.api.post(f"/api/fiscal-years/{self.fy.id}/cloturer/")
        an = Ecriture.objects.get(fiscal_year=fy27, source="anouveaux")
        self.assertEqual(an.lignes.get(compte__numero="11810000").credit, Decimal("29000"))

    def test_perte_portee_en_1189(self):
        self.ecriture("OD", "2026-12-31", "OD9", [self.L("6171", d=50000), self.L("5141", c=50000)])
        self.api.post(f"/api/fiscal-years/{self.fy.id}/cloturer/")
        an = Ecriture.objects.get(source="anouveaux", company=self.co)
        self.assertEqual(an.lignes.get(compte__numero="11890000").debit, Decimal("22000"))


class IndicateursTests(EtatsTests):
    def test_indicateurs_accueil(self):
        r = self.api.get("/api/etats/indicateurs/", {"fiscal_year": self.fy.id})
        d = r.data
        self.assertEqual(d["chiffre_affaires"], Decimal("50000"))
        self.assertEqual(d["achats"], Decimal("20000"))
        self.assertEqual(d["resultat"], Decimal("28000"))
        self.assertEqual(d["banques"], Decimal("120000"))
        self.assertEqual(d["creances_clients"], Decimal("30000"))
        self.assertEqual(d["dettes_fournisseurs"], Decimal("24000"))
        self.assertEqual(d["tva"], Decimal("6000"))
