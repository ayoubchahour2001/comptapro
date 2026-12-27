from django.db import connection
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.accounts.views import (
    CatalogView, ChangePasswordView, CsrfView, LoginView, LogoutView, MeView, UserViewSet,
)
from apps.audit.views import AuditLogViewSet
from apps.chart.views import AccountViewSet, ReferenceAccountViewSet
from apps.companies.views import CompanyViewSet, MembershipViewSet
from apps.fiscal.views import FiscalYearViewSet, SavedPeriodViewSet
from apps.ledger.views import EcritureViewSet, ImportModeleViewSet, JournalViewSet, LigneViewSet
from apps.ledger import imports
from apps.etats import views as etats
from apps.tva import views as tva
from apps.paie import views as paie
from apps.suivi import views as suivi


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return Response({"status": "ok"})


router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("companies", CompanyViewSet, basename="company")
router.register("members", MembershipViewSet, basename="member")
router.register("fiscal-years", FiscalYearViewSet, basename="fiscal-year")
router.register("saved-periods", SavedPeriodViewSet, basename="saved-period")
router.register("reference-accounts", ReferenceAccountViewSet, basename="reference-account")
router.register("accounts", AccountViewSet, basename="account")
router.register("audit-logs", AuditLogViewSet, basename="audit-log")
router.register("journals", JournalViewSet, basename="journal")
router.register("ecritures", EcritureViewSet, basename="ecriture")
router.register("lignes", LigneViewSet, basename="ligne")
router.register("import-modeles", ImportModeleViewSet, basename="import-modele")
router.register("factures", tva.FactureViewSet, basename="facture")
router.register("paie/salaries", paie.SalarieViewSet, basename="salarie")
router.register("tva/declarations", tva.DeclarationViewSet, basename="declaration-tva")

urlpatterns = [
    path("health/", health),
    path("tva/periodes/", tva.PeriodesView.as_view()),
    path("tva/calcul/", tva.CalculView.as_view()),
    path("tva/releve/", tva.ReleveView.as_view()),
    path("tva/delais/", tva.DelaisView.as_view()),
    path("paie/etat/", paie.EtatPaieView.as_view()),
    path("suivi/", suivi.SuiviView.as_view()),
    path("auth/csrf/", CsrfView.as_view()),
    path("auth/login/", LoginView.as_view()),
    path("auth/logout/", LogoutView.as_view()),
    path("auth/me/", MeView.as_view()),
    path("auth/change-password/", ChangePasswordView.as_view()),
    path("catalog/", CatalogView.as_view()),
    path("imports/preview/", imports.PreviewView.as_view()),
    path("imports/commit/", imports.CommitView.as_view()),
    path("imports/modele/", imports.TemplateView.as_view()),
    path("exports/ecritures/", imports.ExportView.as_view()),
    path("etats/balance/", etats.BalanceView.as_view()),
    path("etats/grand-livre/", etats.GrandLivreView.as_view()),
    path("etats/bilan/", etats.BilanView.as_view()),
    path("etats/cpc/", etats.CpcView.as_view()),
    path("etats/indicateurs/", etats.IndicateursView.as_view()),
    path("etats/liasse/", etats.LiasseView.as_view()),
    path("etats/liasse/saisie/", etats.LiasseSaisieView.as_view()),
    path("", include(router.urls)),
]
