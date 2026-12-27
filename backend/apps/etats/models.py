from django.conf import settings
from django.db import models


class LiasseSaisie(models.Model):
    """Données saisies à la main dans les tableaux de la liasse (informations hors comptabilité)."""

    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="+")
    fiscal_year = models.ForeignKey("fiscal.FiscalYear", on_delete=models.CASCADE, related_name="+")
    code = models.CharField("tableau", max_length=12)
    data = models.JSONField("blocs saisis", default=dict)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")

    class Meta:
        verbose_name = "saisie de liasse"
        verbose_name_plural = "saisies de liasse"
        constraints = [models.UniqueConstraint(fields=["fiscal_year", "code"], name="unique_liasse_saisie")]
