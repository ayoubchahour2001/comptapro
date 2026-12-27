from django.conf import settings
from django.db import models

MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août",
        "Septembre", "Octobre", "Novembre", "Décembre"]


class FiscalYear(models.Model):
    """Exercice comptable d'une société (§4)."""

    OUVERT = "ouvert"
    CLOTURE = "cloture"
    STATUTS = [(OUVERT, "Ouvert"), (CLOTURE, "Clôturé")]

    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="fiscal_years")
    code = models.CharField("code", max_length=20)
    libelle = models.CharField("libellé", max_length=100, blank=True)
    date_debut = models.DateField("date de début")
    date_fin = models.DateField("date de fin")
    statut = models.CharField("statut", max_length=10, choices=STATUTS, default=OUVERT)
    cloture_le = models.DateTimeField("clôturé le", null=True, blank=True)
    cloture_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "exercice"
        verbose_name_plural = "exercices"
        ordering = ["company", "-date_debut"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="unique_exercice_code"),
            models.CheckConstraint(condition=models.Q(date_fin__gt=models.F("date_debut")),
                                   name="exercice_dates_coherentes"),
        ]

    def __str__(self):
        return f"Exercice {self.code}"

    @property
    def est_cloture(self):
        return self.statut == self.CLOTURE


class FiscalPeriod(models.Model):
    """Période (mois) d'un exercice — utilisée pour les filtres, la TVA et les verrouillages."""

    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.CASCADE, related_name="periods")
    numero = models.PositiveSmallIntegerField("numéro")
    libelle = models.CharField("libellé", max_length=40)
    date_debut = models.DateField("date de début")
    date_fin = models.DateField("date de fin")
    est_verrouillee = models.BooleanField("verrouillée", default=False)

    class Meta:
        verbose_name = "période"
        verbose_name_plural = "périodes"
        ordering = ["fiscal_year", "numero"]
        constraints = [models.UniqueConstraint(fields=["fiscal_year", "numero"], name="unique_periode")]

    def __str__(self):
        return self.libelle


class SavedPeriod(models.Model):
    """Période personnalisée mémorisée par un utilisateur pour une société (§7.4)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_periods")
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="+")
    nom = models.CharField("nom", max_length=60)
    date_debut = models.DateField("date de début")
    date_fin = models.DateField("date de fin")

    class Meta:
        verbose_name = "période mémorisée"
        verbose_name_plural = "périodes mémorisées"
        ordering = ["nom"]
        constraints = [models.UniqueConstraint(fields=["user", "company", "nom"], name="unique_periode_memo")]
