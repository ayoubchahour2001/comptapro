"""Paie : fiche des salariés et état mensuel saisi par la comptable (pointage, absences, brut, net)."""
from decimal import Decimal

from django.conf import settings
from django.db import models

ZERO = Decimal("0.00")
JOURS_MOIS = Decimal("26")          # jours ouvrables de référence (base CNSS)
CONGES_PAR_MOIS = Decimal("1.5")    # jours de congé acquis par mois de travail (Code du travail, art. 231)


class Salarie(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="salaries")
    matricule = models.CharField(max_length=20, blank=True)
    cin = models.CharField("N° CIN", max_length=20)
    cnss = models.CharField("N° CNSS", max_length=20, blank=True)
    nom = models.CharField(max_length=80)
    prenom = models.CharField("prénom", max_length=80)
    poste = models.CharField(max_length=80, blank=True)
    date_entree = models.DateField("date d'entrée")
    date_sortie = models.DateField("date de sortie", null=True, blank=True)
    salaire_base = models.DecimalField("salaire de base brut mensuel", max_digits=12, decimal_places=2, default=ZERO)
    conges_initial = models.DecimalField("solde de congés à la reprise", max_digits=6, decimal_places=2, default=ZERO)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom", "prenom"]
        constraints = [models.UniqueConstraint(fields=["company", "cin"], name="salarie_cin_unique")]

    def __str__(self):
        return f"{self.nom} {self.prenom}"


class EtatPaie(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="+")
    salarie = models.ForeignKey(Salarie, on_delete=models.CASCADE, related_name="etats")
    mois = models.DateField("mois (1er jour)")
    jours_absence = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    jours_conges = models.DecimalField("congés pris dans le mois", max_digits=5, decimal_places=2, default=ZERO)
    jours_travailles = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    primes = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    salaire_brut = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    brut_manuel = models.BooleanField("brut saisi à la main", default=False)
    salaire_net = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    notes = models.CharField(max_length=200, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["mois"]
        constraints = [models.UniqueConstraint(fields=["salarie", "mois"], name="etat_paie_unique")]
        indexes = [models.Index(fields=["company", "mois"])]
