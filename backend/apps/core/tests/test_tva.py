"""TVA : factures d'achat / de vente, règlements, déclaration mensuelle ou trimestrielle, liquidation."""
from decimal import Decimal

from apps.ledger.models import Ecriture, LigneEcriture
from apps.tva.models import DeclarationTVA, Facture

from .test_comptabilite import Base


class TvaTests(Base):
    def facture(self, type_, numero, date, lignes, tiers=None, **kw):
        return self.api.post("/api/factures/", {
            "type_facture": type_, "numero": numero, "date": date,
            "tiers": (tiers or (self.client_c if type_ == "vente" else self.fourn)).id,
            "lignes": lignes, **kw}, format="json")

    def test_facture_vente_genere_ecriture_et_tva(self):
        r = self.facture("vente", "FV-1", "2026-03-10", [
            {"compte": self.acc("7124").id, "montant_ht": "1000", "taux_tva": "20"},
            {"compte": self.acc("7124").id, "montant_ht": "500", "taux_tva": "10"}])
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Decimal(r.data["total_tva"]), Decimal("250.00"))
        self.assertEqual(Decimal(r.data["total_ttc"]), Decimal("1750.00"))
        e = Ecriture.objects.get(pk=r.data["ecriture"])
        self.assertEqual(e.journal.code, "VE")
        tva = LigneEcriture.objects.filter(ecriture=e, compte__numero__startswith="4455").order_by("-taux_tva")
        self.assertEqual([(l.taux_tva, l.base_ht, l.credit) for l in tva],
                         [(Decimal("20.00"), Decimal("1000.00"), Decimal("200.00")),
                          (Decimal("10.00"), Decimal("500.00"), Decimal("50.00"))])
        # numéro unique par client
        r = self.facture("vente", "FV-1", "2026-03-11", [{"compte": self.acc("7124").id, "montant_ht": "10"}])
        self.assertEqual(r.status_code, 400)

    def test_achat_immobilisation_tva_34551(self):
        r = self.facture("achat", "A-9", "2026-03-02", [
            {"compte": self.acc("2355").id, "montant_ht": "10000", "taux_tva": "20"},
            {"compte": self.acc("6125").id, "montant_ht": "300", "taux_tva": "20"}])
        self.assertEqual(r.status_code, 201, r.content)
        nums = sorted(LigneEcriture.objects.filter(ecriture_id=r.data["ecriture"], compte__numero__startswith="3455")
                      .values_list("compte__numero", "debit"))
        self.assertEqual(nums, [("34551000", Decimal("2000.00")), ("34552000", Decimal("60.00"))])

    def test_declaration_mensuelle_encaissements_et_liquidation(self):
        v = self.facture("vente", "FV-10", "2026-04-05", [{"compte": self.acc("7124").id, "montant_ht": "10000"}],
                         valider=True).data
        a = self.facture("achat", "FA-10", "2026-04-08", [{"compte": self.acc("6125").id, "montant_ht": "4000"}],
                         valider=True).data
        # aucun règlement : rien d'exigible en encaissements, tout en débits
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-04-01", "fin": "2026-04-30"})
        self.assertEqual(Decimal(r.data["collectee"]["total"]), 0)
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-04-01", "fin": "2026-04-30", "mode": "debits"})
        self.assertEqual(Decimal(r.data["collectee"]["total"]), Decimal("2000.00"))
        self.assertEqual(Decimal(r.data["deductible"]["total"]), Decimal("800.00"))
        self.assertEqual(Decimal(r.data["tva_due"]), Decimal("1200.00"))
        # règlements en avril (banque) → déclaration d'avril
        self.assertEqual(self.api.post(f"/api/factures/{v['id']}/regler/", {"date": "2026-04-20", "mode": "4"},
                                       format="json").status_code, 200)
        self.assertEqual(self.api.post(f"/api/factures/{a['id']}/regler/", {"date": "2026-04-25", "mode": "2"},
                                       format="json").status_code, 200)
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-04-01", "fin": "2026-04-30"})
        self.assertEqual(Decimal(r.data["tva_due"]), Decimal("1200.00"))
        rel = r.data["deductible"]["releve"]
        self.assertEqual(len(rel), 1)
        self.assertEqual(rel[0]["numero_facture"], "FA-10")
        self.assertEqual(rel[0]["mode_paiement"], "Chèque")
        # enregistrement, validation → écriture de liquidation équilibrée
        d = self.api.post("/api/tva/declarations/", {"debut": "2026-04-01", "fin": "2026-04-30",
                                                     "periodicite": "mensuelle"}, format="json").data
        r = self.api.post(f"/api/tva/declarations/{d['id']}/valider/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        e = Ecriture.objects.get(pk=r.data["ecriture"])
        lignes = {l.compte.numero[:4]: (l.debit, l.credit) for l in e.lignes.select_related("compte")}
        self.assertEqual(lignes["4455"], (Decimal("2000.00"), Decimal("0")))
        self.assertEqual(lignes["3455"], (Decimal("0"), Decimal("800.00")))
        self.assertEqual(lignes["4456"], (Decimal("0"), Decimal("1200.00")))
        # la liquidation n'est pas recomptée dans les périodes suivantes
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-04-01", "fin": "2026-04-30"})
        self.assertEqual(Decimal(r.data["tva_due"]), Decimal("1200.00"))
        for fmt, sig in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            r = self.api.get(f"/api/tva/declarations/{d['id']}/exporter/", {"export": fmt})
            self.assertTrue(r.content.startswith(sig))

    def test_credit_reporte_trimestre_suivant(self):
        a = self.facture("achat", "FA-1", "2026-02-01", [{"compte": self.acc("6125").id, "montant_ht": "5000"}],
                         valider=True).data
        self.api.post(f"/api/factures/{a['id']}/regler/", {"date": "2026-02-10", "mode": "4"}, format="json")
        d = self.api.post("/api/tva/declarations/", {"debut": "2026-01-01", "fin": "2026-03-31",
                                                     "periodicite": "trimestrielle"}, format="json").data
        self.assertEqual(Decimal(d["credit_reporter"]), Decimal("1000.00"))
        self.api.post(f"/api/tva/declarations/{d['id']}/valider/", {}, format="json")
        v = self.facture("vente", "FV-2", "2026-05-01", [{"compte": self.acc("7124").id, "montant_ht": "8000"}],
                         valider=True).data
        self.api.post(f"/api/factures/{v['id']}/regler/", {"date": "2026-05-15", "mode": "1"}, format="json")
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-04-01", "fin": "2026-06-30"})
        self.assertEqual(Decimal(r.data["credit_anterieur"]), Decimal("1000.00"))
        self.assertEqual(Decimal(r.data["tva_due"]), Decimal("600.00"))
        r = self.api.get("/api/tva/periodes/", {"fiscal_year": self.fy.id, "periodicite": "trimestrielle"})
        self.assertEqual(len(r.data["periodes"]), 4)
        self.assertEqual(r.data["periodes"][0]["statut"], "validee")

    def test_ecriture_saisie_sans_facture_taux_deduit(self):
        self.vente("2026-06-03", "V77", Decimal("1500"))
        r = self.api.get("/api/tva/calcul/", {"debut": "2026-06-01", "fin": "2026-06-30"})
        self.assertEqual(Decimal(r.data["collectee"]["par_taux"][0]["taux"]), Decimal("20"))
        self.assertEqual(Decimal(r.data["collectee"]["par_taux"][0]["base_ht"]), Decimal("1500"))
        self.assertTrue(r.data["avertissements"])

    def test_droits(self):
        lecteur = self.client_for(self.compta, self.co)
        self.assertEqual(lecteur.get("/api/factures/").status_code, 200)
        d = self.api.post("/api/tva/declarations/", {"debut": "2026-01-01", "fin": "2026-01-31"}, format="json").data
        self.assertEqual(lecteur.post(f"/api/tva/declarations/{d['id']}/valider/", {}, format="json").status_code, 403)
        self.assertEqual(DeclarationTVA.objects.count(), 1)
        self.assertEqual(Facture.objects.count(), 0)
