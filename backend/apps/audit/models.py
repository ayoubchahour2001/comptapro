from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """
    Journal des opérations sensibles (§22.4). Les lignes ne sont jamais
    modifiées ni supprimées par l'application.
    """

    created_at = models.DateTimeField("date et heure", auto_now_add=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="utilisateur", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    username = models.CharField("identifiant", max_length=150, blank=True)
    company = models.ForeignKey(
        "companies.Company", verbose_name="société", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="audit_logs",
    )
    action = models.CharField("action", max_length=60, db_index=True)
    object_type = models.CharField("type d'objet", max_length=60, blank=True)
    object_id = models.CharField("identifiant objet", max_length=64, blank=True)
    object_repr = models.CharField("objet", max_length=255, blank=True)
    old_values = models.JSONField("ancienne valeur", null=True, blank=True)
    new_values = models.JSONField("nouvelle valeur", null=True, blank=True)
    reason = models.TextField("motif", blank=True)
    ip_address = models.GenericIPAddressField("adresse IP", null=True, blank=True)

    class Meta:
        verbose_name = "historique"
        verbose_name_plural = "historique des opérations"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "-created_at"])]

    def __str__(self):
        return f"{self.created_at:%d/%m/%Y %H:%M} {self.username} {self.action}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise RuntimeError("Une ligne d'historique ne peut pas être modifiée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Une ligne d'historique ne peut pas être supprimée.")
