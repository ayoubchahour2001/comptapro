from decimal import Decimal

from django.conf import settings
from django.db import models

ZERO = Decimal("0.00")


class Journal(models.Model):
    """Journal comptable d'une société (§7)."""

    VENTE, ACHAT, BANQUE, CAISSE, OD, PAIE, IMPORT, ANOUVEAUX = (
        "vente", "achat", "banque", "caisse", "od", "paie", "import", "anouveaux")
    TYPES = [
        (VENTE, "Ventes"), (ACHAT, "Achats"), (BANQUE, "Banque"), (CAISSE, "Caisse"),
        (OD, "Opérations diverses"), (PAIE, "Paie"), (IMPORT, "Importations"), (ANOUVEAUX, "À-nouveaux"),
    ]

    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="journals")
    code = models.CharField("code", max_length=6)
    libelle = models.CharField("nom", max_length=100)
    type_journal = models.CharField("type", max_length=12, choices=TYPES, default=OD)
    compte_contrepartie = models.ForeignKey(
        "chart.Account", verbose_name="compte de trésorerie", null=True, blank=True,
        on_delete=models.PROTECT, related_name="+",
        help_text="Banque ou caisse associée (journaux de trésorerie).",
    )
    est_actif = models.BooleanField("actif", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "journal"
        verbose_name_plural = "journaux"
        ordering = ["company", "code"]
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="unique_journal_code")]

    def __str__(self):
        return f"{self.code} — {self.libelle}"


class Ecriture(models.Model):
    """Écriture comptable (pièce) : un en-tête et au moins deux lignes équilibrées (§8)."""

    BROUILLARD = "brouillard"
    VALIDEE = "validee"
    STATUTS = [(BROUILLARD, "Brouillard"), (VALIDEE, "Validée")]

    SAISIE, IMPORT, ANOUVEAUX, EXTOURNE = "saisie", "import", "anouveaux", "extourne"
    SOURCES = [(SAISIE, "Saisie"), (IMPORT, "Import Excel"), (ANOUVEAUX, "À-nouveaux"), (EXTOURNE, "Extourne")]

    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="ecritures")
    fiscal_year = models.ForeignKey("fiscal.FiscalYear", on_delete=models.PROTECT, related_name="ecritures")
    journal = models.ForeignKey(Journal, on_delete=models.PROTECT, related_name="ecritures")
    date = models.DateField("date")
    numero_piece = models.CharField("n° de pièce", max_length=30)
    reference = models.CharField("référence", max_length=60, blank=True)
    libelle = models.CharField("libellé", max_length=200, blank=True)
    statut = models.CharField("statut", max_length=12, choices=STATUTS, default=BROUILLARD)
    source = models.CharField("origine", max_length=12, choices=SOURCES, default=SAISIE)
    extourne_de = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="extournes", verbose_name="extourne de")
    origine_exercice = models.ForeignKey("fiscal.FiscalYear", null=True, blank=True, on_delete=models.CASCADE,
                                         related_name="anouveaux_generes",
                                         help_text="Exercice clôturé ayant généré ces à-nouveaux.")
    total = models.DecimalField("total", max_digits=16, decimal_places=2, default=ZERO)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    validated_at = models.DateTimeField("validée le", null=True, blank=True)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "écriture"
        verbose_name_plural = "écritures"
        ordering = ["date", "journal__code", "numero_piece", "id"]
        indexes = [
            models.Index(fields=["company", "fiscal_year", "journal", "date"]),
            models.Index(fields=["company", "numero_piece"]),
            models.Index(fields=["company", "statut"]),
        ]

    def __str__(self):
        return f"{self.journal.code} {self.numero_piece} du {self.date:%d/%m/%Y}"


class LigneEcriture(models.Model):
    ecriture = models.ForeignKey(Ecriture, on_delete=models.CASCADE, related_name="lignes")
    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="+")
    ordre = models.PositiveSmallIntegerField(default=0)
    compte = models.ForeignKey("chart.Account", on_delete=models.PROTECT, related_name="lignes",
                               verbose_name="compte général")
    compte_auxiliaire = models.ForeignKey("chart.Account", null=True, blank=True, on_delete=models.PROTECT,
                                          related_name="lignes_auxiliaires", verbose_name="compte auxiliaire")
    libelle = models.CharField("libellé", max_length=200, blank=True)
    piece = models.CharField("n° de pièce de la ligne", max_length=30, blank=True)
    # lignes de TVA (4455 / 3455) : taux et base hors taxe, renseignés par la saisie des factures
    taux_tva = models.DecimalField("taux de TVA", max_digits=5, decimal_places=2, null=True, blank=True)
    base_ht = models.DecimalField("base HT", max_digits=16, decimal_places=2, null=True, blank=True)
    debit = models.DecimalField("débit", max_digits=16, decimal_places=2, default=ZERO)
    credit = models.DecimalField("crédit", max_digits=16, decimal_places=2, default=ZERO)
    echeance = models.DateField("échéance", null=True, blank=True)
    lettrage = models.CharField("code de lettrage", max_length=3, blank=True, db_index=True)
    date_lettrage = models.DateField("date du lettrage", null=True, blank=True)

    class Meta:
        verbose_name = "ligne d'écriture"
        verbose_name_plural = "lignes d'écriture"
        ordering = ["ecriture", "ordre", "id"]
        indexes = [
            models.Index(fields=["company", "compte"]),
            models.Index(fields=["company", "compte_auxiliaire"]),
            models.Index(fields=["company", "debit"]),
            models.Index(fields=["company", "credit"]),
        ]


class ImportModele(models.Model):
    """Modèle d'import Excel : correspondance des colonnes mémorisée (§11.9)."""

    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="modeles_import")
    nom = models.CharField("nom du modèle", max_length=80)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Vide = journal lu dans la colonne Journal du fichier.")
    mapping = models.JSONField("correspondance des colonnes", default=dict)
    en_tetes = models.BooleanField("première ligne = en-têtes", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "modèle d'import"
        verbose_name_plural = "modèles d'import"
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["company", "nom"], name="unique_modele_import")]

    def __str__(self):
        return self.nom
