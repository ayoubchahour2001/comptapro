from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models

from apps.core.permissions import ROLES, ROLE_COMPTABLE

ice_validator = RegexValidator(r"^\d{15}$", "L'ICE doit comporter exactement 15 chiffres.")


class Company(models.Model):
    """Dossier comptable = société indépendante (§3, §24)."""

    TVA_MENSUELLE = "mensuelle"
    TVA_TRIMESTRIELLE = "trimestrielle"
    REGIMES_TVA = [(TVA_MENSUELLE, "Déclaration mensuelle"), (TVA_TRIMESTRIELLE, "Déclaration trimestrielle")]

    # Identité
    raison_sociale = models.CharField("raison sociale", max_length=200, unique=True)
    nom_commercial = models.CharField("nom commercial", max_length=200, blank=True)
    forme_juridique = models.CharField("forme juridique", max_length=50, blank=True,
                                       help_text="SARL, SARL AU, SA, SNC, personne physique…")
    capital = models.DecimalField("capital social", max_digits=16, decimal_places=2, null=True, blank=True)
    activite = models.CharField("activité", max_length=200, blank=True)

    # Identifiants légaux (Maroc)
    ice = models.CharField("ICE", max_length=15, blank=True, validators=[ice_validator])
    identifiant_fiscal = models.CharField("identifiant fiscal (IF)", max_length=20, blank=True)
    registre_commerce = models.CharField("registre de commerce (RC)", max_length=30, blank=True)
    taxe_professionnelle = models.CharField("taxe professionnelle", max_length=20, blank=True)
    cnss = models.CharField("n° CNSS", max_length=20, blank=True)

    # Coordonnées
    adresse = models.TextField("adresse", blank=True)
    ville = models.CharField("ville", max_length=100, blank=True)
    code_postal = models.CharField("code postal", max_length=10, blank=True)
    pays = models.CharField("pays", max_length=60, default="Maroc")
    telephone = models.CharField("téléphone", max_length=30, blank=True)
    email = models.EmailField("e-mail", blank=True)

    # Paramètres comptables
    devise = models.CharField("devise", max_length=3, default="MAD")
    mois_debut_exercice = models.PositiveSmallIntegerField(
        "mois de début d'exercice", default=1,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    longueur_comptes = models.PositiveSmallIntegerField(
        "longueur des comptes généraux", default=0,
        help_text="0 = longueur libre. Sinon, nombre de chiffres imposé (ex. 8 → 34210000).",
    )

    # TVA (§16)
    assujetti_tva = models.BooleanField("assujetti à la TVA", default=True)
    regime_tva = models.CharField("périodicité TVA", max_length=15, choices=REGIMES_TVA, default=TVA_MENSUELLE)

    is_active = models.BooleanField("active", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "société"
        verbose_name_plural = "sociétés"
        ordering = ["raison_sociale"]

    def __str__(self):
        return self.raison_sociale

    def clean(self):
        if self.longueur_comptes and not 4 <= self.longueur_comptes <= 12:
            raise ValidationError({"longueur_comptes": "Choisir 0 (libre) ou une longueur entre 4 et 12."})


class Membership(models.Model):
    """Affectation d'un utilisateur à une société avec un profil et des droits ajustables (§22)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField("profil", max_length=20, choices=list(ROLES.items()), default=ROLE_COMPTABLE)
    extra_permissions = models.JSONField("permissions ajoutées", default=list, blank=True)
    revoked_permissions = models.JSONField("permissions retirées", default=list, blank=True)
    is_active = models.BooleanField("actif", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "affectation"
        verbose_name_plural = "affectations"
        constraints = [models.UniqueConstraint(fields=["user", "company"], name="unique_membership")]

    def __str__(self):
        return f"{self.user} → {self.company} ({self.get_role_display()})"
