"""Factures d'achat / de vente et déclarations de TVA (mensuelles ou trimestrielles)."""
from decimal import Decimal

from django.conf import settings
from django.db import models

ZERO = Decimal("0.00")

TAUX_TVA = [Decimal("20"), Decimal("14"), Decimal("10"), Decimal("7"), Decimal("0")]


class Facture(models.Model):
    ACHAT, VENTE = "achat", "vente"
    TYPES = [(ACHAT, "Facture d'achat"), (VENTE, "Facture de vente")]
    # codes du relevé des déductions DGI (SIMPL-TVA)
    ESPECES, CHEQUE, PRELEVEMENT, VIREMENT, EFFET, COMPENSATION, AUTRE = "1", "2", "3", "4", "5", "6", "7"
    MODES_PAIEMENT = [(ESPECES, "Espèces"), (CHEQUE, "Chèque"), (PRELEVEMENT, "Prélèvement"), (VIREMENT, "Virement"),
                      (EFFET, "Effet"), (COMPENSATION, "Compensation"), (AUTRE, "Autres")]

    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="factures")
    type_facture = models.CharField("type", max_length=6, choices=TYPES)
    numero = models.CharField("n° de facture", max_length=40)
    date = models.DateField("date de facture")
    echeance = models.DateField("échéance", null=True, blank=True)
    tiers = models.ForeignKey("chart.Account", on_delete=models.PROTECT, related_name="factures",
                              verbose_name="client / fournisseur")
    libelle = models.CharField("désignation", max_length=200, blank=True)
    journal = models.ForeignKey("ledger.Journal", on_delete=models.PROTECT, related_name="+")
    ecriture = models.OneToOneField("ledger.Ecriture", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="facture")
    total_ht = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    total_tva = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    total_ttc = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    # règlement (sert au calcul de la TVA selon les encaissements / paiements)
    date_paiement = models.DateField("date de paiement", null=True, blank=True)
    mode_paiement = models.CharField("mode de paiement", max_length=1, choices=MODES_PAIEMENT, blank=True)
    ecriture_reglement = models.OneToOneField("ledger.Ecriture", null=True, blank=True, on_delete=models.SET_NULL,
                                              related_name="reglement_de")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["company", "type_facture", "tiers", "numero"],
                                               name="facture_unique_par_tiers")]
        indexes = [models.Index(fields=["company", "type_facture", "date"]),
                   models.Index(fields=["company", "date_paiement"])]

    def __str__(self):
        return f"{self.get_type_facture_display()} {self.numero}"


class FactureLigne(models.Model):
    facture = models.ForeignKey(Facture, on_delete=models.CASCADE, related_name="lignes")
    ordre = models.PositiveSmallIntegerField(default=0)
    compte = models.ForeignKey("chart.Account", on_delete=models.PROTECT, related_name="+",
                               verbose_name="compte de charge / produit / immobilisation")
    libelle = models.CharField(max_length=200, blank=True)
    montant_ht = models.DecimalField(max_digits=16, decimal_places=2)
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("20"))
    montant_tva = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)

    class Meta:
        ordering = ["ordre", "id"]


class DeclarationTVA(models.Model):
    MENSUELLE, TRIMESTRIELLE = "mensuelle", "trimestrielle"
    PERIODICITES = [(MENSUELLE, "Mensuelle"), (TRIMESTRIELLE, "Trimestrielle")]
    ENCAISSEMENTS, DEBITS = "encaissements", "debits"
    MODES = [(ENCAISSEMENTS, "Encaissements / paiements"), (DEBITS, "Débits (date de facture)")]
    BROUILLON, VALIDEE, DEPOSEE = "brouillon", "validee", "deposee"
    STATUTS = [(BROUILLON, "Brouillon"), (VALIDEE, "Validée"), (DEPOSEE, "Déposée")]

    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="declarations_tva")
    periodicite = models.CharField(max_length=13, choices=PERIODICITES)
    mode = models.CharField("régime", max_length=13, choices=MODES, default=ENCAISSEMENTS)
    debut = models.DateField()
    fin = models.DateField()
    statut = models.CharField(max_length=9, choices=STATUTS, default=BROUILLON)
    tva_collectee = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    tva_deductible = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    credit_anterieur = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    tva_due = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    credit_reporter = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    donnees = models.JSONField(default=dict, blank=True)
    # corrections du relevé des déductions saisies à l'écran : {"regime": "1", "<clé ligne>": {"designation", "prorata"}}
    releve_edits = models.JSONField(default=dict, blank=True)
    ecriture = models.OneToOneField("ledger.Ecriture", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="declaration_tva")
    date_depot = models.DateField(null=True, blank=True)
    reference_depot = models.CharField(max_length=60, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-debut"]
        constraints = [models.UniqueConstraint(fields=["company", "debut", "fin"], name="declaration_tva_unique")]

    def __str__(self):
        return f"TVA {self.debut:%m/%Y} – {self.fin:%m/%Y}"


class DelaiExclusion(models.Model):
    """Facture fournisseur retirée de la liste des délais de paiement (accord particulier avec le fournisseur)."""
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="+")
    ligne = models.OneToOneField("ledger.LigneEcriture", on_delete=models.CASCADE, related_name="delai_exclusion")
    motif = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class DeclarationDelais(models.Model):
    """Suivi de la déclaration des délais de paiement (trimestrielle) : déposée ou non."""
    BROUILLON, DEPOSEE = "brouillon", "deposee"
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="declarations_delais")
    annee = models.PositiveSmallIntegerField()
    trimestre = models.PositiveSmallIntegerField()
    statut = models.CharField(max_length=9, default=BROUILLON, choices=[(BROUILLON, "Brouillon"), (DEPOSEE, "Déposée")])
    date_depot = models.DateField(null=True, blank=True)
    reference_depot = models.CharField(max_length=60, blank=True)
    nb_factures = models.PositiveIntegerField(default=0)
    montant = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "annee", "trimestre"], name="decl_delais_unique")]
        ordering = ["-annee", "-trimestre"]
