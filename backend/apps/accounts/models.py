from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """
    Utilisateur de l'application.
    `is_superuser` = Administrateur général (accès à toutes les sociétés).
    Les droits par société sont portés par companies.Membership.
    """

    telephone = models.CharField("téléphone", max_length=30, blank=True)
    must_change_password = models.BooleanField("doit changer son mot de passe", default=False)

    class Meta:
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"
        ordering = ["username"]

    @property
    def full_name(self):
        return self.get_full_name() or self.username
