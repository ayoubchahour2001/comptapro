"""
Isolation stricte des sociétés (cahier des charges §3.3 et §23).

Le frontend envoie l'identifiant de la société active dans l'en-tête
`X-Company-Id`. Chaque vue « par société » :
  1. vérifie que l'utilisateur est bien affecté à cette société ;
  2. filtre systématiquement les données sur cette société ;
  3. force la société lors des créations (jamais lue dans le corps de la requête).
"""
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from .permissions import HasCompanyPermission, get_membership

COMPANY_HEADER = "HTTP_X_COMPANY_ID"


def resolve_company(request):
    from apps.companies.models import Company

    raw = request.META.get(COMPANY_HEADER) or request.query_params.get("company")
    if not raw:
        raise ValidationError({"detail": "Aucune société active : en-tête X-Company-Id manquant."})
    try:
        company_id = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({"detail": "Identifiant de société invalide."})

    company = Company.objects.filter(pk=company_id).first()
    if company is None:
        raise NotFound("Société introuvable.")
    user = request.user
    if not user.is_superuser:
        if not company.is_active or get_membership(user, company) is None:
            raise PermissionDenied("Vous n'avez pas accès à cette société.")
    return company


class CompanyScopedMixin:
    """À combiner avec un ViewSet DRF. Le modèle doit avoir un champ `company`."""

    permission_classes = [HasCompanyPermission]
    permission_map: dict = {}
    company_field = "company"

    def get_company(self):
        if not hasattr(self, "_company"):
            self._company = resolve_company(self.request)
        return self._company

    def get_required_permission(self):
        action = getattr(self, "action", None)
        if action in self.permission_map:
            return self.permission_map[action]
        if self.request is not None and self.request.method in self.permission_map:  # vues simples (APIView)
            return self.permission_map[self.request.method]
        return self.permission_map.get("*")

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.filter(**{self.company_field: self.get_company()})

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if getattr(self, "request", None) is not None and self.request.user.is_authenticated:
            try:
                ctx["company"] = self.get_company()
            except Exception:  # documentation / schéma
                pass
        return ctx
