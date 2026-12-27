"""
Tests des évolutions issues de la recette utilisateur (« Remarques de test ») :
saisie (sous-comptes, n° de pièce par ligne), recherche, balance sans mouvement,
import avec correspondance des colonnes, liasse fiscale, tableau de bord multi-dossiers.
"""
import io
import json
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from apps.chart.models import Account
from apps.companies.models import Company
from apps.ledger.models import Ecriture, LigneEcriture

from .test_comptabilite import Base, EtatsTests


class SaisieComptesTests(Base):
    def test_prochain_sous_compte_creation_et_avertissement(self):
        r = self.api.get("/api/accounts/prochain-sous-compte/", {"prefixe": "4411"})
        self.assertEqual(r.status_code, 200, r.content)
        num = r.data["numero"]
        self.assertTrue(num.startswith("4411") and len(num) == 8)
        r = self.api.post("/api/accounts/", {"numero": num, "libelle": "Fournisseur X"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data.get("avertissements") or [], [])
        # même libellé → créé mais signalé
        r2 = self.api.get("/api/accounts/prochain-sous-compte/", {"prefixe": "4411"})
        self.assertNotEqual(r2.data["numero"], num)
        r2 = self.api.post("/api/accounts/", {"numero": r2.data["numero"], "libelle": "fournisseur x"}, format="json")
        self.assertEqual(r2.status_code, 201, r2.content)
        self.assertTrue(r2.data["avertissements"])
        # modification du libellé
        r3 = self.api.patch(f"/api/accounts/{r.data['id']}/", {"libelle": "Fournisseur X SARL"}, format="json")
        self.assertEqual(r3.status_code, 200, r3.content)
        # suppression possible tant qu'il n'est pas mouvementé
        self.assertEqual(self.api.delete(f"/api/accounts/{r2.data['id']}/").status_code, 204)

    def test_suppression_refusee_si_mouvemente(self):
        a = Account.objects.create(company=self.co, numero="61110001", libelle="Achats X")
        self.ecriture("AC", "2026-03-01", "A1", [{"compte": a.id, "debit": "10", "credit": "0"},
                                                 self.L("5141", c=10)])
        r = self.api.delete(f"/api/accounts/{a.id}/")
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Account.objects.filter(pk=a.id).exists())

    def test_piece_par_ligne(self):
        body = {"journal": self.J["AC"].id, "date": "2026-04-02", "numero_piece": "P1", "libelle": "Achat",
                "valider": True, "lignes": [
                    {**self.L("6111", d=100), "piece": "FA-889"},
                    {**self.L("5141", c=100)}]}
        r = self.api.post("/api/ecritures/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        pieces = sorted(LigneEcriture.objects.filter(ecriture_id=r.data["id"]).values_list("piece", flat=True))
        self.assertEqual(pieces, ["FA-889", "P1"])


class RechercheTests(EtatsTests):
    def test_recherche_montant_tous_journaux(self):
        r = self.api.get("/api/lignes/", {"montant": "30000"})
        self.assertEqual(r.status_code, 200, r.content)
        rows = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertEqual({x["journal_code"] for x in rows}, {"BQ"})
        self.assertEqual(len(rows), 2)

    def test_recherche_compte_et_libelle(self):
        r = self.api.get("/api/lignes/", {"compte": "5141 0000"})
        rows = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertEqual(len(rows), 3)
        r = self.api.get("/api/lignes/", {"libelle": "client a"})
        rows = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertTrue(rows)


class BalanceSansMouvementTests(EtatsTests):
    def test_comptes_a_zero_affiches(self):
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id})
        n1 = len(r.data["lignes"])
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id, "sans_mouvement": "1"})
        nums = [l["numero"] for l in r.data["lignes"]]
        self.assertGreater(len(nums), n1)
        self.assertIn("11190000", nums)   # capital non appelé, jamais mouvementé
        r = self.api.get("/api/etats/balance/", {"fiscal_year": self.fy.id, "sans_mouvement": "1", "export": "xlsx"})
        self.assertEqual(r.status_code, 200)


class ImportCorrespondanceTests(Base):
    def fichier(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Jour", "Code jnl", "N° facture", "Cpt", "Texte", "Mt D", "Mt C"])
        ws.append(["05/03/2026", "AC", "F1", "61110000", "Achat mars", 100, None])
        ws.append(["05/03/2026", "AC", "F1", "51410000", "Achat mars", None, 100])
        ws.append(["12/04/2026", "VE", "V1", "51410000", "Vente avril", 50, None])
        ws.append(["12/04/2026", "VE", "V1", "71240000", "Vente avril", None, 50])
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("perso.xlsx", buf.getvalue())

    def test_correspondance_et_journal_du_fichier(self):
        mapping = {"date": 0, "journal": 1, "piece": 2, "compte": 3, "libelle": 4, "debit": 5, "credit": 6}
        f = self.fichier()
        r = self.api.post("/api/imports/preview/", {"fichier": f, "journal": "fichier",
                                                    "mapping": json.dumps(mapping)}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["nb_erreurs"], 0, r.data)
        self.assertIn("entetes", r.data)
        f.seek(0)
        r = self.api.post("/api/imports/commit/", {"fichier": f, "journal": "fichier", "mapping": json.dumps(mapping)},
                          format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        es = {(e.journal.code, e.date.month) for e in Ecriture.objects.filter(company=self.co)}
        self.assertEqual(es, {("AC", 3), ("VE", 4)})

    def test_modele_enregistre(self):
        r = self.api.post("/api/import-modeles/", {"nom": "Banque", "mapping": {"date": 0}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(len(self.api.get("/api/import-modeles/").data), 1)


class LiasseTests(EtatsTests):
    def test_liasse_complete_et_equilibree(self):
        r = self.api.get("/api/etats/liasse/", {"fiscal_year": self.fy.id})
        self.assertEqual(r.status_code, 200, r.content)
        tables = r.data["tableaux"]
        self.assertGreaterEqual(len(tables), 28)
        t1 = next(t for t in tables if t["code"] == "T1")
        self.assertEqual([c["label"] for c in t1["colonnes"]][2:4], ["Brut", "Amortissements et provisions"])
        t2 = next(t for t in tables if t["code"] == "T2")
        tot = lambda t: [l for l in t["lignes"] if "c" in l and l.get("s") == "total"][-1]["c"]  # noqa: E731
        self.assertEqual(Decimal(str(tot(t1)[4])), Decimal(str(tot(t2)[2])))

    def test_exports_et_saisie(self):
        for e, sig in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            r = self.api.get("/api/etats/liasse/", {"fiscal_year": self.fy.id, "export": e})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.content.startswith(sig))
        r = self.api.put("/api/etats/liasse/saisie/", {"fiscal_year": self.fy.id, "code": "T21",
                         "data": {"reint_courantes": [["Amendes", "1 500,00"]]}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c = self.client_for(self.compta, self.co)
        self.assertEqual(c.get("/api/etats/liasse/", {"fiscal_year": self.fy.id, "tableau": "T1"}).status_code, 200)


class TableauDeBordTests(EtatsTests):
    def test_dossiers_et_devise(self):
        r = self.api.get("/api/companies/tableau-de-bord/")
        self.assertEqual(r.status_code, 200, r.content)
        d = next(x for x in r.data if x["id"] == self.co.id)
        self.assertEqual(Decimal(str(d["chiffre_affaires"])), Decimal("50000"))
        self.assertEqual(d["devise"], "MAD")
        self.assertTrue(d["exercices"])
        r = self.api.patch(f"/api/companies/{self.co.id}/", {"devise": "EUR"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Company.objects.get(pk=self.co.id).devise, "EUR")

    def test_copier_plan(self):
        Account.objects.create(company=self.co, numero="44110003", libelle="Fournisseur X")
        r = self.api.post(f"/api/companies/{self.co.id}/copier-plan/", {"cibles": [self.co_b.id]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(Account.objects.filter(company=self.co_b, libelle="Fournisseur X").exists())
        self.assertTrue(Account.objects.filter(company=self.co_b, libelle="Fournisseur A").exists())
        # deuxième passage : rien de nouveau
        r = self.api.post(f"/api/companies/{self.co.id}/copier-plan/", {"cibles": [self.co_b.id]}, format="json")
        self.assertEqual(r.data["resultats"][0]["crees"], 0)


class CollectifProtegeTests(Base):
    def test_collectif_non_renumerotable_et_tiers_propose(self):
        coll = self.acc("3421")
        r = self.api.patch(f"/api/accounts/{coll.id}/", {"numero": "34210006", "libelle": "Client carte"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("collectif", str(r.data["numero"]))
        r = self.api.patch(f"/api/accounts/{coll.id}/", {"libelle": "Clients"}, format="json")
        self.assertEqual(r.status_code, 200)
        r = self.api.get("/api/accounts/prochain-sous-compte/", {"collectif": coll.id})
        r = self.api.post("/api/accounts/", {"numero": r.data["numero"], "libelle": "Client carte", "type_compte": "auxiliaire",
                                             "compte_collectif": coll.id}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = self.ecriture("VE", "2026-05-02", "V9", [self.L("3421", d=120), self.L("7124", c=100), self.L("4455", c=20)])
        self.assertEqual(r.status_code, 400)
        self.assertIn("compte collectif", str(r.data))
