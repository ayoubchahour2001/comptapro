from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit.services import diff, log_action, snapshot
from apps.companies.models import Company, Membership
from apps.core.permissions import (
    PERMISSIONS, ROLES, IsGeneralAdmin, permissions_for_membership,
)

from .models import User
from .serializers import ChangePasswordSerializer, LoginSerializer, UserSerializer


def user_context(user):
    """Profil + sociétés accessibles avec rôle et permissions effectives."""
    companies = []
    if user.is_superuser:
        for c in Company.objects.order_by("raison_sociale"):
            companies.append({
                "id": c.id, "raison_sociale": c.raison_sociale, "is_active": c.is_active,
                "role": "admin_general", "role_label": "Administrateur général",
                "permissions": sorted(PERMISSIONS),
            })
    else:
        qs = (Membership.objects.filter(user=user, is_active=True, company__is_active=True)
              .select_related("company").order_by("company__raison_sociale"))
        for m in qs:
            companies.append({
                "id": m.company_id, "raison_sociale": m.company.raison_sociale,
                "is_active": m.company.is_active, "role": m.role,
                "role_label": ROLES.get(m.role, m.role),
                "permissions": sorted(permissions_for_membership(m)),
            })
    data = UserSerializer(user).data
    data["companies"] = companies
    return data


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        s = LoginSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        user = authenticate(request, username=s.validated_data["username"],
                            password=s.validated_data["password"])
        if user is None:
            log_action(request=request, action="connexion_echec",
                       object_repr=s.validated_data["username"][:150])
            return Response({"detail": "Identifiant ou mot de passe incorrect."},
                            status=status.HTTP_400_BAD_REQUEST)
        login(request, user)
        log_action(request=request, user=user, action="connexion", instance=user)
        return Response(user_context(user))


class LogoutView(APIView):
    def post(self, request):
        log_action(request=request, action="deconnexion", instance=request.user)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):
        return Response(user_context(request.user))


class ChangePasswordView(APIView):
    def post(self, request):
        s = ChangePasswordSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        user = request.user
        user.set_password(s.validated_data["new_password"])
        user.must_change_password = False
        user.save()
        update_session_auth_hash(request, user)
        log_action(request=request, action="mot_de_passe", instance=user)
        return Response({"detail": "Mot de passe modifié."})


class CatalogView(APIView):
    """Profils et permissions disponibles (pour l'écran des droits)."""

    def get(self, request):
        from apps.core.permissions import ROLE_PERMISSIONS
        return Response({
            "roles": [{"code": k, "label": v, "permissions": sorted(ROLE_PERMISSIONS[k])}
                      for k, v in ROLES.items()],
            "permissions": [{"code": k, "label": v} for k, v in PERMISSIONS.items()],
        })


class UserViewSet(viewsets.ModelViewSet):
    """Gestion globale des comptes utilisateurs — administrateur général uniquement."""

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsGeneralAdmin]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.query_params.get("q")
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q)
                           | Q(last_name__icontains=q) | Q(email__icontains=q))
        return qs

    def perform_create(self, serializer):
        user = serializer.save()
        log_action(request=self.request, action="utilisateur.creation", instance=user,
                   new=snapshot(user, ["username", "first_name", "last_name", "email",
                                       "is_active", "is_superuser"]))

    def perform_update(self, serializer):
        fields = ["username", "first_name", "last_name", "email", "is_active", "is_superuser",
                  "telephone"]
        before = snapshot(serializer.instance, fields)
        if serializer.instance == self.request.user and (
            serializer.validated_data.get("is_superuser") is False
            or serializer.validated_data.get("is_active") is False
        ):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"detail": "Vous ne pouvez pas retirer vos propres droits d'administrateur."})
        user = serializer.save()
        old, new = diff(before, snapshot(user, fields))
        if "password" in serializer.validated_data:
            new["password"] = "(réinitialisé)"
        log_action(request=self.request, action="utilisateur.modification", instance=user,
                   old=old, new=new)
