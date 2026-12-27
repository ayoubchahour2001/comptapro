from django.core.exceptions import ValidationError
from django.db import models

TYPES_COLLECTIF = [
    ("", "—"),
    ("client", "Clients"),
    ("fournisseur", "Fournisseurs"),
    ("personnel", "Personnel"),
    ("associe", "Associés"),
    ("autre", "Autres tiers"),
]

CLASSES = {
    "1": "Financement permanent",
    "2": "Actif immobilisé",
    "3": "Actif circulant",
    "4": "Passif circulant",
    "5": "Trésorerie",
    "6": "Charges",
    "7": "Produits",
    "8": "Résultats",
}


class ReferenceAccount(models.Model):
    """Référentiel général commun à toutes les sociétés (§3.4, §6.1)."""

    numero = models.CharField("numéro", max_length=12, unique=True)
    libelle = models.CharField("intitulé", max_length=200)
    classe = models.CharField("classe", max_length=1, db_index=True)
    est_imputable = models.BooleanField("imputable", default=True)
    type_collectif = models.CharField("collectif", max_length=15, choices=TYPES_COLLECTIF, blank=True)
    lettrable = models.BooleanField("lettrable", default=False)

    class Meta:
        verbose_name = "compte du référentiel"
        verbose_name_plural = "référentiel général"
        ordering = ["numero"]

    def __str__(self):
        return f"{self.numero} {self.libelle}"


class Account(models.Model):
    """
    Compte du plan comptable propre à une société.

    - Compte général : numéro numérique (classe 1 à 8).
    - Compte auxiliaire (client, fournisseur…) : code alphanumérique rattaché
      à un compte collectif (ex. C0001 → 3421 Clients).
    """

    GENERAL = "general"
    AUXILIAIRE = "auxiliaire"
    TYPES = [(GENERAL, "Compte général"), (AUXILIAIRE, "Compte auxiliaire")]

    company = models.ForeignKey("companies.Company", on_delete=models.PROTECT, related_name="accounts")
    numero = models.CharField("numéro", max_length=20)
    libelle = models.CharField("intitulé", max_length=200)
    type_compte = models.CharField("type", max_length=12, choices=TYPES, default=GENERAL)
    classe = models.CharField("classe", max_length=1, db_index=True, editable=False)
    type_collectif = models.CharField(
        "compte collectif de", max_length=15, choices=TYPES_COLLECTIF, blank=True,
        help_text="Renseigné sur un compte général qui centralise des comptes auxiliaires.",
    )
    compte_collectif = models.ForeignKey(
        "self", verbose_name="compte collectif", null=True, blank=True,
        on_delete=models.PROTECT, related_name="auxiliaires",
    )
    reference = models.ForeignKey(ReferenceAccount, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+", verbose_name="compte du référentiel")
    lettrable = models.BooleanField("lettrable", default=False)
    est_actif = models.BooleanField("actif", default=True)

    # Informations tiers (comptes auxiliaires)
    ice = models.CharField("ICE", max_length=15, blank=True)
    identifiant_fiscal = models.CharField("IF", max_length=20, blank=True)
    adresse = models.TextField("adresse", blank=True)
    telephone = models.CharField("téléphone", max_length=30, blank=True)
    email = models.EmailField("e-mail", blank=True)
    notes = models.TextField("notes", blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "compte"
        verbose_name_plural = "plan comptable"
        ordering = ["company", "numero"]
        constraints = [models.UniqueConstraint(fields=["company", "numero"], name="unique_compte_societe")]
        indexes = [
            models.Index(fields=["company", "type_compte", "numero"]),
            models.Index(fields=["company", "libelle"]),
        ]

    def __str__(self):
        return f"{self.numero} {self.libelle}"

    def clean(self):
        errors = {}
        numero = (self.numero or "").strip().upper()
        self.numero = numero
        if self.type_compte == self.GENERAL:
            if not numero.isdigit():
                errors["numero"] = "Un compte général ne contient que des chiffres."
            elif numero[0] not in CLASSES:
                errors["numero"] = "Le premier chiffre doit être une classe de 1 à 8."
            elif len(numero) < 4:
                errors["numero"] = "Un compte imputable comporte au moins 4 chiffres."
            elif self.company_id and self.company.longueur_comptes and len(numero) != self.company.longueur_comptes:
                errors["numero"] = (f"La société impose des comptes de {self.company.longueur_comptes} chiffres "
                                    f"(ex. {numero[:4].ljust(self.company.longueur_comptes, '0')}).")
            if self.compte_collectif_id:
                errors["compte_collectif"] = "Seul un compte auxiliaire est rattaché à un collectif."
        else:
            if not numero.isalnum() or len(numero) > 20:
                errors["numero"] = "Code auxiliaire : lettres et chiffres uniquement (20 max)."
            if not self.compte_collectif_id:
                errors["compte_collectif"] = "Un compte auxiliaire doit être rattaché à un compte collectif."
            else:
                coll = self.compte_collectif
                if coll.company_id != self.company_id:
                    errors["compte_collectif"] = "Compte collectif d'une autre société."
                elif coll.type_compte != self.GENERAL or not coll.type_collectif:
                    errors["compte_collectif"] = f"Le compte {coll.numero} n'est pas un compte collectif."
            self.type_collectif = ""
        if errors:
            raise ValidationError(errors)
        if self.type_compte == self.GENERAL:
            self.classe = numero[0]
        elif self.compte_collectif_id:
            self.classe = self.compte_collectif.classe

    def save(self, *args, **kwargs):
        if not self.classe:
            if self.type_compte == self.GENERAL and self.numero:
                self.classe = self.numero[0]
            elif self.compte_collectif_id:
                self.classe = self.compte_collectif.classe
        super().save(*args, **kwargs)
