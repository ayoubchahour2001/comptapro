from django.db.models import Q
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.serializers import UserSerializer
from apps.audit.services import diff, log_action, snapshot
from apps.core.mixins import CompanyScopedMixin
from apps.core.permissions import has_perm

from .models import Company, Membership
from .serializers import CompanySerializer, MembershipSerializer

COMPANY_FIELDS = [f for f in CompanySerializer.Meta.fields
                  if f not in ("id", "created_at", "updated_at", "initialiser_plan", "premier_exercice")]


class CompanyViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """
    Sociétés accessibles à l'utilisateur.
    Création et activation/désactivation : administrateur général.
    Modification des paramètres : permission « societe.modifier » sur la société.
    """

    serializer_class = CompanySerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = Company.objects.all()
        if not user.is_superuser:
            qs = qs.filter(is_active=True, memberships__user=user, memberships__is_active=True)
        return qs.distinct()

    def retrieve(self, request, *args, **kwargs):
        company = self.get_object()
        if not has_perm(request.user, company, "societe.consulter"):
            raise PermissionDenied("Vous n'avez pas accès à cette société.")
        return Response(self.get_serializer(company).data)

    def perform_create(self, serializer):
        if not self.request.user.is_superuser:
            raise PermissionDenied("Seul l'administrateur général peut créer une société.")
        init_plan = serializer.validated_data.pop("initialiser_plan", True)
        first_year = serializer.validated_data.pop("premier_exercice", None)
        company = serializer.save()
        log_action(request=self.request, company=company, action="societe.creation",
                   instance=company, new=snapshot(company, COMPANY_FIELDS))

        if init_plan:
            from apps.chart.services import init_chart_from_reference
            created = init_chart_from_reference(company)
            log_action(request=self.request, company=company, action="plan.initialisation",
                       instance=company, new={"comptes_crees": created})
        from apps.ledger.services import create_default_journals
        create_default_journals(company)
        if first_year:
            import datetime
            from apps.fiscal.services import create_fiscal_year, default_bounds
            debut, fin = default_bounds(company, first_year)
            fy = create_fiscal_year(company=company, code=str(first_year), date_debut=debut,
                                    date_fin=fin, user=self.request.user)
            log_action(request=self.request, company=company, action="exercice.creation", instance=fy,
                       new={"code": fy.code, "date_debut": debut.isoformat(), "date_fin": fin.isoformat()})

    def perform_update(self, serializer):
        company = serializer.instance
        user = self.request.user
        if not has_perm(user, company, "societe.modifier"):
            raise PermissionDenied("Vous n'avez pas le droit de modifier cette société.")
        if "is_active" in serializer.validated_data and not user.is_superuser:
            raise PermissionDenied("Seul l'administrateur général peut activer ou désactiver une société.")
        for opt in ("initialiser_plan", "premier_exercice"):
            serializer.validated_data.pop(opt, None)
        before = snapshot(company, COMPANY_FIELDS)
        company = serializer.save()
        old, new = diff(before, snapshot(company, COMPANY_FIELDS))
        if new:
            log_action(request=self.request, company=company, action="societe.modification",
                       instance=company, old=old, new=new)


    @action(detail=False, methods=["get"], url_path="tableau-de-bord")
    def tableau_de_bord(self, request):
        """Mes dossiers : pour chaque société, exercices, exercice courant, CA, résultat, devise."""
        import datetime
        from apps.etats.services import indicateurs
        from apps.fiscal.models import FiscalYear
        from apps.ledger.models import Ecriture
        today = datetime.date.today()
        out = []
        for c in self.get_queryset().order_by("raison_sociale"):
            if not has_perm(request.user, c, "societe.consulter"):
                continue
            fys = list(FiscalYear.objects.filter(company=c).order_by("-date_debut"))
            cur = next((f for f in fys if f.date_debut <= today <= f.date_fin), None) or (fys[0] if fys else None)
            fy_id = request.query_params.get(f"fy_{c.id}")
            if fy_id:
                cur = next((f for f in fys if str(f.id) == fy_id), cur)
            ind = indicateurs(c, cur) if cur else {}
            out.append({
                "id": c.id, "raison_sociale": c.raison_sociale, "forme_juridique": getattr(c, "forme_juridique", ""),
                "ville": getattr(c, "ville", ""), "devise": c.devise, "is_active": c.is_active,
                "regime_tva": c.regime_tva, "identifiant_fiscal": c.identifiant_fiscal, "ice": c.ice,
                "exercices": [{"id": f.id, "code": f.code, "date_debut": f.date_debut, "date_fin": f.date_fin,
                               "statut": f.statut} for f in fys],
                "exercice_courant": cur.id if cur else None,
                "chiffre_affaires": ind.get("chiffre_affaires", 0),
                "resultat": ind.get("resultat", 0),
                "nb_ecritures": ind.get("nb_ecritures", 0),
                "brouillards": ind.get("brouillards", 0),
                "derniere_saisie": (Ecriture.objects.filter(company=c).order_by("-created_at")
                                    .values_list("created_at", flat=True).first()),
            })
        return Response(out)

    @action(detail=True, methods=["post"], url_path="copier-plan")
    def copier_plan(self, request, pk=None):
        """Copie le plan comptable (comptes, sous-comptes et, en option, comptes auxiliaires) vers d'autres sociétés."""
        from django.db import transaction
        from apps.chart.models import Account
        source = self.get_object()
        if not has_perm(request.user, source, "plan.consulter"):
            raise PermissionDenied("Vous n'avez pas accès au plan de cette société.")
        cibles = request.data.get("cibles") or []
        if cibles == "toutes":
            cibles = [c.id for c in self.get_queryset() if c.id != source.id]
        avec_aux = request.data.get("auxiliaires", True) not in (False, "0", "false")
        targets = list(self.get_queryset().filter(pk__in=[int(x) for x in cibles if str(x).isdigit()])
                       .exclude(pk=source.pk))
        if not targets:
            raise ValidationError({"cibles": "Choisissez au moins une société de destination."})
        src = list(Account.objects.filter(company=source, est_actif=True)
                   .select_related("compte_collectif").order_by("type_compte", "numero"))
        resultats = []
        for t in targets:
            if not has_perm(request.user, t, "plan.creer"):
                resultats.append({"id": t.id, "raison_sociale": t.raison_sociale, "crees": 0, "existants": 0,
                                  "ignores": [], "erreur": "Droit « créer un compte » manquant."})
                continue
            L = t.longueur_comptes or 0

            def conv(num):
                if not num.isdigit() or len(num) == L:
                    return num
                if not L:  # longueur libre : réutiliser le compte existant de même racine (44110000 ↔ 4411)
                    court = num.rstrip("0").ljust(4, "0")
                    for cand in (num, court):
                        if cand in existing:
                            return cand
                    return num
                if len(num) < L:
                    return num.ljust(L, "0")
                return num[:L] if set(num[L:]) <= {"0"} else None

            existing = {a.numero: a for a in Account.objects.filter(company=t)}
            crees, deja, ignores = 0, 0, []
            with transaction.atomic():
                for a in src:
                    if a.type_compte == Account.GENERAL:
                        n = conv(a.numero)
                        coll = None
                    else:
                        if not avec_aux:
                            continue
                        n = a.numero
                        cn = conv(a.compte_collectif.numero) if a.compte_collectif else None
                        coll = existing.get(cn)
                        if coll is None:
                            ignores.append(f"{a.numero} : collectif absent")
                            continue
                    if n is None:
                        ignores.append(f"{a.numero} : trop long pour des comptes de {L} chiffres")
                        continue
                    if n in existing:
                        deja += 1
                        continue
                    new = Account(company=t, numero=n, libelle=a.libelle, type_compte=a.type_compte,
                                  type_collectif=a.type_collectif, compte_collectif=coll, reference=a.reference,
                                  lettrable=a.lettrable, ice=a.ice, identifiant_fiscal=a.identifiant_fiscal,
                                  adresse=a.adresse, telephone=a.telephone, email=a.email)
                    new.save()
                    existing[n] = new
                    crees += 1
                log_action(request=request, company=t, action="plan.copie", instance=t,
                           new={"source": source.raison_sociale, "comptes_crees": crees})
            resultats.append({"id": t.id, "raison_sociale": t.raison_sociale, "crees": crees,
                              "existants": deja, "ignores": ignores[:50]})
        return Response({"resultats": resultats})


class MembershipViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    """Utilisateurs affectés à la société active et leurs droits."""

    queryset = Membership.objects.select_related("user").order_by("user__username")
    serializer_class = MembershipSerializer
    permission_map = {"*": "utilisateurs.gerer"}
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def _guard_self(self, membership):
        if membership.user_id == self.request.user.id and not self.request.user.is_superuser:
            raise ValidationError({"detail": "Vous ne pouvez pas modifier vos propres droits."})

    def perform_create(self, serializer):
        m = serializer.save(company=self.get_company())
        log_action(request=self.request, company=m.company, action="membre.ajout", instance=m,
                   new={"utilisateur": m.user.username, "profil": m.role})

    def perform_update(self, serializer):
        self._guard_self(serializer.instance)
        fields = ["role", "extra_permissions", "revoked_permissions", "is_active"]
        before = snapshot(serializer.instance, fields)
        m = serializer.save()
        old, new = diff(before, snapshot(m, fields))
        log_action(request=self.request, company=m.company, action="membre.modification",
                   instance=m, old=old, new=new)

    def perform_destroy(self, instance):
        self._guard_self(instance)
        log_action(request=self.request, company=instance.company, action="membre.retrait",
                   instance=instance, old={"utilisateur": instance.user.username, "profil": instance.role})
        instance.delete()

    @action(detail=False, methods=["get"])
    def candidats(self, request):
        """Utilisateurs actifs pouvant être ajoutés à la société."""
        company = self.get_company()
        qs = User.objects.filter(is_active=True).exclude(memberships__company=company)
        q = request.query_params.get("q")
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
        return Response([{"id": u.id, "username": u.username, "full_name": u.full_name}
                         for u in qs.order_by("username")[:50]])

    @action(detail=False, methods=["post"], url_path="creer-utilisateur")
    def creer_utilisateur(self, request):
        """Crée un nouvel utilisateur et l'affecte directement à la société active."""
        company = self.get_company()
        role = request.data.get("role", "comptable")
        user_data = {k: request.data.get(k) for k in
                     ("username", "first_name", "last_name", "email", "password") if request.data.get(k) is not None}
        user_data["must_change_password"] = True
        us = UserSerializer(data=user_data)
        us.is_valid(raise_exception=True)
        if us.validated_data.get("is_superuser"):
            raise PermissionDenied()
        user = us.save()
        ms = MembershipSerializer(data={"user_id": user.id, "role": role}, context={"company": company})
        ms.is_valid(raise_exception=True)
        m = ms.save(company=company)
        log_action(request=request, company=company, action="membre.ajout", instance=m,
                   new={"utilisateur": user.username, "profil": m.role, "nouveau_compte": True})
        return Response(MembershipSerializer(m).data, status=status.HTTP_201_CREATED)
