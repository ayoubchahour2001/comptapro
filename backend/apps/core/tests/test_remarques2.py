"""Deuxième recette : lettrage, relevé des déductions DGI (ZIP SIMPL-TVA), délais de paiement, paie, suivi, IF."""
import datetime
import io
import zipfile
from decimal import Decimal

from apps.chart.models import Account
from apps.ledger.models import LigneEcriture

from .test_comptabilite import Base


class LettrageTests(Base):
    def setUp(self):
        super().setUp()
        self.ecriture("AC", "2026-03-01", "A1", [self.L("6125", d=1000), self.L("34552", d=200), self.L(None, c=1200, aux=self.fourn)])
        self.ecriture("BQ", "2026-03-20", "B1", [self.L(None, d=1200, aux=self.fourn), self.L("5141", c=1200)])
        self.ecriture("AC", "2026-04-01", "A2", [self.L("6125", d=500), self.L("34552", d=100), self.L(None, c=600, aux=self.fourn)])
        self.ecriture("BQ", "2026-04-20", "B2", [self.L(None, d=600, aux=self.fourn), self.L("5141", c=600)])
        self.f = Account.objects.get(company=self.co, numero="F0001")

    def lignes(self):
        return list(LigneEcriture.objects.filter(compte_auxiliaire=self.f).order_by("ecriture__date"))

    def test_codes_uniques_et_equilibre(self):
        l = self.lignes()
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[0].id, l[2].id]}, format="json")
        self.assertEqual(r.status_code, 400)  # 1200 ≠ 600
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[0].id, l[1].id]}, format="json")
        self.assertEqual(r.data["code"], "A")
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[2].id, l[3].id]}, format="json")
        self.assertEqual(r.data["code"], "B")
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[2].id, l[3].id]}, format="json")
        self.assertEqual(r.status_code, 400)  # déjà lettrées
        r = self.api.get("/api/lignes/", {"compte_id": self.f.id, "lettre": "non"})
        self.assertEqual(r.data["count"], 0)
        self.api.post("/api/lignes/delettrer/", {"lignes": [l[0].id]}, format="json")
        self.assertEqual(LigneEcriture.objects.filter(compte_auxiliaire=self.f, lettrage="").count(), 2)
        # le code libéré est réutilisé, B reste pris
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[0].id, l[1].id]}, format="json")
        self.assertEqual(r.data["code"], "A")

    def test_lettrage_partiel_et_auto(self):
        l = self.lignes()
        r = self.api.post("/api/lignes/lettrer/", {"lignes": [l[0].id, l[3].id], "partiel": True}, format="json")
        self.assertEqual(r.data["code"], "a")
        self.api.post("/api/lignes/delettrer/", {"lignes": [l[0].id]}, format="json")
        r = self.api.post("/api/lignes/lettrage-auto/", {"compte": self.f.id}, format="json")
        self.assertEqual(r.data["paires"], 2)

    def test_lecteur_ne_lettre_pas(self):
        lecteur = self.client_for(self.lecteur, self.co) if hasattr(self, "lecteur") else None
        if lecteur is None:
            return
        l = self.lignes()
        self.assertEqual(lecteur.post("/api/lignes/lettrer/", {"lignes": [l[0].id, l[1].id]}, format="json").status_code, 403)


class ReleveDgiTests(Base):
    def setUp(self):
        super().setUp()
        self.co.identifiant_fiscal = "40123456"
        self.co.save()
        Account.objects.filter(company=self.co, numero="F0001").update(identifiant_fiscal="1234567", ice="001234567000089")
        self.f = Account.objects.get(company=self.co, numero="F0001")

    def achat(self, numero, date, ht, payee=None, mode="2"):
        r = self.api.post("/api/factures/", {"type_facture": "achat", "numero": numero, "date": date, "tiers": self.f.id,
                                             "libelle": "Achat de fournitures",
                                             "lignes": [{"compte": self.acc("6125").id, "montant_ht": ht, "taux_tva": "20"}],
                                             "valider": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        if payee:
            self.api.post(f"/api/factures/{r.data['id']}/regler/", {"date": payee, "mode": mode}, format="json")
        return r.data

    def test_reglement_lettre_et_releve(self):
        self.achat("FA-1", "2026-05-02", "1000", payee="2026-05-20")
        self.assertEqual(LigneEcriture.objects.filter(compte_auxiliaire=self.f).exclude(lettrage="").count(), 2)
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-05-01", "fin": "2026-05-31"})
        rel = r.data["deductible"]["releve"][0]
        self.assertEqual((rel["mois"], rel["regime"], rel["prorata"], rel["mode_code"]), ("mai", "1", "100", "2"))
        self.assertEqual(rel["designation"], "Achat de fournitures")

    def test_ecriture_hors_module_paiement_par_lettrage(self):
        self.ecriture("AC", "2026-05-03", "AX", [self.L("6125", d=500), self.L("34552", d=100), self.L(None, c=600, aux=self.fourn)])
        self.ecriture("BQ", "2026-06-10", "BX", [self.L(None, d=600, aux=self.fourn), self.L("5141", c=600)])
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-05-01", "fin": "2026-05-31"})
        self.assertEqual(len(r.data["deductible"]["releve"]), 1)  # non rapprochée : à sa date
        l = list(LigneEcriture.objects.filter(compte_auxiliaire=self.f).values_list("id", flat=True))
        self.api.post("/api/lignes/lettrer/", {"lignes": l}, format="json")
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-05-01", "fin": "2026-05-31"})
        self.assertEqual(len(r.data["deductible"]["releve"]), 0)  # payée en juin → déduite en juin
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-06-01", "fin": "2026-06-30"})
        rel = r.data["deductible"]["releve"][0]
        self.assertEqual((rel["date_paiement"], rel["mode_code"]), ("2026-06-10", "4"))

    def test_edits_et_zip_simpl(self):
        self.achat("FA-7", "2026-07-01", "2500", payee="2026-07-15", mode="4")
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-07-01", "fin": "2026-07-31"})
        cle = r.data["deductible"]["releve"][0]["cle"]
        r = self.api.post("/api/tva/releve/", {"debut": "2026-07-01", "fin": "2026-07-31", "regime": "2",
                                               "lignes": {cle: {"designation": "Prestation de service", "prorata": "80"}}},
                          format="json")
        self.assertEqual(r.status_code, 200, r.content)
        rel = r.data["deductible"]["releve"][0]
        self.assertEqual((rel["designation"], rel["prorata"], rel["regime"]), ("Prestation de service", "80", "2"))
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-07-01", "fin": "2026-07-31", "export": "edi", "controle": 1})
        self.assertEqual(r.data["erreurs"], [])
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-07-01", "fin": "2026-07-31", "export": "edi"})
        self.assertEqual(r.status_code, 200, getattr(r, "data", r.content))
        z = zipfile.ZipFile(io.BytesIO(r.content))
        xml = z.read(z.namelist()[0]).decode()
        order = ["<identifiantFiscal>40123456</identifiantFiscal>", "<annee>2026</annee>", "<periode>7</periode>",
                 "<regime>2</regime>", "<releveDeductions>", "<rd>", "<ord>1</ord>", "<num>FA-7</num>",
                 "<des>Prestation de service</des>", "<mht>2500.00</mht>", "<tva>500.00</tva>", "<ttc>3000.00</ttc>",
                 "<refF><if>1234567</if><nom>", "<ice>001234567000089</ice></refF>", "<tx>20.00</tx>",
                 "<mp><id>4</id></mp>", "<dpai>2026-07-15</dpai>", "<dfac>2026-07-01</dfac>"]
        pos = [xml.find(x) for x in order]
        self.assertTrue(all(p >= 0 for p in pos), xml)
        self.assertEqual(pos, sorted(pos))

    def test_zip_refuse_sans_if(self):
        self.co.identifiant_fiscal = ""
        self.co.save()
        self.achat("FA-8", "2026-08-01", "100", payee="2026-08-02")
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-08-01", "fin": "2026-08-31", "export": "edi", "forcer": 1})
        self.assertEqual(r.status_code, 409)

    def test_recherche_factures(self):
        self.achat("FA-9", "2026-09-01", "1000")
        self.achat("FA-10", "2026-09-05", "300")
        self.assertEqual(len(self.api.get("/api/factures/", {"montant": "1 200,00"}).data["results"]), 1)
        self.assertEqual(len(self.api.get("/api/factures/", {"date": "2026-09-05"}).data["results"]), 1)
        self.assertEqual(len(self.api.get("/api/factures/", {"q": "FA-"}).data["results"]), 2)


class DelaisTests(ReleveDgiTests):
    def test_factures_60_jours_et_masquage(self):
        self.achat("D-1", "2026-01-10", "1000")
        self.achat("D-2", "2026-03-01", "500", payee="2026-03-10")
        r = self.api.get("/api/tva/delais/", {"date_ref": "2026-04-01"})
        dep = [x for x in r.data["factures"] if x["depasse"]]
        self.assertEqual([x["numero_facture"] for x in dep], ["D-1"])
        self.assertEqual(dep[0]["jours_retard"], (datetime.date(2026, 4, 1) - datetime.date(2026, 3, 11)).days)
        self.api.post("/api/tva/delais/", {"action": "masquer", "ligne": dep[0]["ligne_id"], "motif": "accord 120 j"},
                      format="json")
        r = self.api.get("/api/tva/delais/", {"date_ref": "2026-04-01"})
        self.assertEqual(r.data["resume"]["depassees"], 0)
        self.assertEqual(r.data["resume"]["masquees"], 1)
        r = self.api.post("/api/tva/delais/", {"action": "declarer", "annee": 2026, "trimestre": 1}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.api.get("/api/tva/delais/", {"date_ref": "2026-04-01", "export": "xlsx"})
        self.assertTrue(r.content.startswith(b"PK"))


class PaieTests(Base):
    def test_etat_mensuel_absences_et_conges(self):
        r = self.api.post("/api/paie/salaries/", {"cin": "ab123456", "cnss": "112233", "nom": "Alaoui", "prenom": "Sara",
                                                  "date_entree": "2025-06-01", "salaire_base": "5200",
                                                  "conges_initial": "3"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sid = r.data["id"]
        r = self.api.get("/api/paie/etat/", {"mois": "2026-10"})
        self.assertEqual(Decimal(r.data["lignes"][0]["salaire_brut"]), Decimal("5200.00"))
        r = self.api.put("/api/paie/etat/", {"mois": "2026-10", "lignes": [
            {"salarie": sid, "jours_absence": "2", "jours_conges": "1", "primes": "300", "salaire_net": "4600"}]},
            format="json")
        self.assertEqual(r.status_code, 200, r.content)
        l = r.data["lignes"][0]
        self.assertEqual(Decimal(l["jours_travailles"]), Decimal("24"))
        self.assertEqual(Decimal(l["salaire_brut"]), Decimal("5100.00"))  # 5200 × 24/26 + 300
        self.assertEqual(Decimal(l["conges_restants"]), Decimal("3.5"))   # 3 + 1,5 − 1
        r = self.api.get(f"/api/paie/salaries/{sid}/fiche/")
        self.assertEqual(len(r.data["historique"]), 1)
        r = self.api.put("/api/paie/etat/", {"mois": "2026-10", "lignes": [{"salarie": sid, "jours_absence": "40"}]},
                         format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.get("/api/paie/etat/", {"mois": "2026-10", "export": "xlsx"})
        self.assertTrue(r.content.startswith(b"PK"))

    def test_entree_en_cours_de_mois(self):
        r = self.api.post("/api/paie/salaries/", {"cin": "X1", "nom": "B", "prenom": "C", "date_entree": "2026-10-16",
                                                  "salaire_base": "6000"}, format="json")
        r = self.api.get("/api/paie/etat/", {"mois": "2026-10"})
        self.assertLess(Decimal(r.data["lignes"][0]["jours_ouvrables"]), Decimal("26"))
        self.assertEqual(self.api.get("/api/paie/etat/", {"mois": "2026-09"}).data["lignes"], [])


class SuiviTests(Base):
    def test_suivi_trois_parties(self):
        self.ecriture("AC", "2026-01-05", "A1", [self.L("6125", d=100), self.L(None, c=100, aux=self.fourn)])
        self.ecriture("AC", "2026-05-05", "A5", [self.L("6125", d=100), self.L(None, c=100, aux=self.fourn)])
        r = self.api.get("/api/suivi/", {"fiscal_year": self.fy.id})
        self.assertEqual(r.status_code, 200, r.content)
        ac = next(j for j in r.data["journaux"] if j["code"] == "AC")
        self.assertEqual(ac["dernier"], "2026-05-01")
        self.assertEqual(len(r.data["mois"]), 12)
        self.assertTrue(any(l["numero"] == "F0001" for l in r.data["lettrage"]))
        r = self.api.post("/api/suivi/", {"code": "cnss", "mois": "2026-01-01"}, format="json")
        self.assertEqual(r.status_code, 200)
        r = self.api.get("/api/suivi/", {"fiscal_year": self.fy.id})
        cnss = next(d for d in r.data["declarations"] if d["code"] == "cnss")
        self.assertEqual(cnss["dernier"], "2026-01-01")

    def test_if_obligatoire(self):
        r = self.api.post("/api/companies/", {"raison_sociale": "Sans IF", "premier_exercice": 2026}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("identifiant_fiscal", r.data)
        r = self.api.get("/api/companies/tableau-de-bord/")
        self.assertIn("identifiant_fiscal", r.data[0])
