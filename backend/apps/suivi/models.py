from django.conf import settings
from django.db import models


class SuiviDeclaration(models.Model):
    """Déclarations suivies à la main (IR sur salaires, CNSS, acomptes d'IS…) : faite ou non, par période."""
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="+")
    code = models.CharField(max_length=20)
    mois = models.DateField("période (1er jour du mois)")
    fait = models.BooleanField(default=True)
    date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code", "mois"], name="suivi_decl_unique")]
