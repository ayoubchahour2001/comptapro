import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.services import diff, log_action, snapshot
from apps.core.mixins import CompanyScopedMixin

from .models import CLASSES, Account, ReferenceAccount
from .services import init_chart_from_reference

ACCOUNT_FIELDS = ["numero", "libelle", "type_compte", "type_collectif", "compte_collectif",
                  "lettrable", "est_actif", "ice", "identifiant_fiscal", "adresse", "telephone",
                  "email", "notes"]


class ReferenceAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReferenceAccount
        fields = ["id", "numero", "libelle", "classe", "est_imputable", "type_collectif", "lettrable"]


class ReferenceAccountViewSet(viewsets.ReadOnlyModelViewSet):
    """Référentiel général (CGNC) en consultation."""

    queryset = ReferenceAccount.objects.all()
    serializer_class = ReferenceAccountSerializer
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("classe"):
            qs = qs.filter(classe=p["classe"])
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(numero__startswith=q) | Q(libelle__icontains=q))
        return qs


class AccountSerializer(serializers.ModelSerializer):
    type_compte_label = serializers.CharField(source="get_type_compte_display", read_only=True)
    type_collectif_label = serializers.CharField(source="get_type_collectif_display", read_only=True)
    classe_label = serializers.SerializerMethodField()
    compte_collectif_numero = serializers.CharField(source="compte_collectif.numero", read_only=True, default=None)
    compte_collectif_libelle = serializers.CharField(source="compte_collectif.libelle", read_only=True, default=None)
    nb_auxiliaires = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Account
        fields = [
            "id", "numero", "libelle", "type_compte", "type_compte_label", "classe", "classe_label",
            "type_collectif", "type_collectif_label", "compte_collectif", "compte_collectif_numero",
            "compte_collectif_libelle", "lettrable", "est_actif", "ice", "identifiant_fiscal",
            "adresse", "telephone", "email", "notes", "nb_auxiliaires", "created_at", "updated_at",
        ]
        read_only_fields = ["classe", "est_actif", "created_at", "updated_at"]

    def get_classe_label(self, obj):
        return CLASSES.get(obj.classe, "")

    def validate_compte_collectif(self, value):
        if value is not None and value.company_id != self.context["company"].id:
            raise serializers.ValidationError("Compte introuvable.")
        return value

    def validate(self, attrs):
        if self.instance is not None and "type_compte" in attrs and attrs["type_compte"] != self.instance.type_compte:
            raise serializers.ValidationError({"type_compte": "Le type d'un compte ne peut pas être changé."})
        if (self.instance is not None and self.instance.type_collectif and "numero" in attrs
                and attrs["numero"].strip().upper() != self.instance.numero):
            raise serializers.ValidationError({"numero": (
                f"{self.instance.numero} est un compte collectif ({self.instance.libelle}) : son numéro ne peut pas être "
                "changé. Pour un nouveau client ou fournisseur, créez un sous-compte (compte de tiers) rattaché à ce collectif.")})
        company = self.context["company"]
        instance = copy.copy(self.instance) if self.instance is not None else Account(company=company)
        for key, value in attrs.items():
            setattr(instance, key, value)
        instance.company = company
        try:
            instance.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        dup = Account.objects.filter(company=company, numero=instance.numero)
        if self.instance is not None:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError({"numero": f"Le compte {instance.numero} existe déjà."})
        attrs["numero"] = instance.numero
        attrs["type_collectif"] = instance.type_collectif
        return attrs


class AccountViewSet(CompanyScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                     mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """
    Plan comptable de la société active. Un compte mouvementé ne peut pas être
    supprimé : il est désactivé pour préserver la traçabilité (§6.2).
    """

    queryset = Account.objects.select_related("compte_collectif")
    serializer_class = AccountSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    permission_map = {
        "destroy": "plan.supprimer", "prochain_sous_compte": "plan.consulter", "doublons": "plan.consulter",
        "list": "plan.consulter", "retrieve": "plan.consulter", "collectifs": "plan.consulter",
        "resume": "plan.consulter",
        "create": "plan.creer", "partial_update": "plan.modifier",
        "desactiver": "plan.desactiver", "reactiver": "plan.desactiver",
        "initialiser": "plan.importer",
    }

    def get_queryset(self):
        qs = super().get_queryset().annotate(
            nb_auxiliaires=Count("auxiliaires", filter=Q(auxiliaires__est_actif=True)))
        p = self.request.query_params
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(numero__istartswith=q) | Q(libelle__icontains=q))
        if p.get("classe"):
            qs = qs.filter(classe=p["classe"])
        if p.get("type_compte"):
            qs = qs.filter(type_compte=p["type_compte"])
        if p.get("type_collectif"):
            qs = qs.filter(Q(type_collectif=p["type_collectif"])
                           | Q(compte_collectif__type_collectif=p["type_collectif"]))
        if p.get("compte_collectif"):
            qs = qs.filter(compte_collectif_id=p["compte_collectif"])
        actif = p.get("actif")
        if actif in ("1", "true", "oui"):
            qs = qs.filter(est_actif=True)
        elif actif in ("0", "false", "non"):
            qs = qs.filter(est_actif=False)
        if p.get("libelle_exact"):
            qs = qs.filter(libelle__iexact=p["libelle_exact"].strip())
        if p.get("lettrable") in ("1", "true"):
            qs = qs.filter(lettrable=True)
        return qs.order_by("numero")

    def _doublons(self, account):
        qs = Account.objects.filter(company=account.company, libelle__iexact=account.libelle.strip()).exclude(pk=account.pk)
        return [f"Le compte {a.numero} porte déjà le libellé « {a.libelle} »." for a in qs[:3]]

    def create(self, request, *args, **kwargs):
        resp = super().create(request, *args, **kwargs)
        resp.data["avertissements"] = self._doublons(Account.objects.get(pk=resp.data["id"]))
        return resp

    def partial_update(self, request, *args, **kwargs):
        resp = super().partial_update(request, *args, **kwargs)
        resp.data["avertissements"] = self._doublons(Account.objects.get(pk=resp.data["id"]))
        return resp

    def destroy(self, request, pk=None):
        """Suppression autorisée uniquement pour un compte jamais mouvementé (débit et crédit à zéro)."""
        from apps.ledger.models import Journal, LigneEcriture
        account = self.get_object()
        if LigneEcriture.objects.filter(Q(compte=account) | Q(compte_auxiliaire=account)).exists():
            return Response({"detail": f"Le compte {account.numero} a des écritures : il ne peut pas être supprimé "
                                       "(désactivez-le à la place)."}, status=400)
        if account.auxiliaires.exists():
            return Response({"detail": f"Le compte {account.numero} a des sous-comptes rattachés."}, status=400)
        if Journal.objects.filter(compte_contrepartie=account).exists():
            return Response({"detail": f"Le compte {account.numero} est le compte de trésorerie d'un journal."}, status=400)
        log_action(request=request, company=account.company, action="compte.suppression", instance=account,
                   old=snapshot(account, ACCOUNT_FIELDS))
        account.delete()
        return Response(status=204)

    @action(detail=False, methods=["get"], url_path="prochain-sous-compte")
    def prochain_sous_compte(self, request):
        """Numéro proposé pour un nouveau sous-compte : ex. collectif 44110000 → 44110003."""
        company = self.get_company()
        cid = request.query_params.get("collectif")
        coll = Account.objects.filter(company=company, pk=cid).first() if str(cid or "").isdigit() else None
        pref = "".join(ch for ch in request.query_params.get("prefixe", "") if ch.isdigit())
        if coll is None and len(pref) >= 4:
            L = company.longueur_comptes or 8
            coll = (Account.objects.filter(company=company, type_compte=Account.GENERAL,
                                           numero=pref.ljust(L, "0")[:max(L, len(pref))]).first()
                    or Account(company=company, numero=pref.ljust(L, "0")))
        if coll is None:
            return Response({"numero": ""})
        prefix = coll.numero.rstrip("0")
        prefix = prefix if len(prefix) >= 4 else coll.numero[:4]
        length = company.longueur_comptes or max(8, len(coll.numero))
        width = max(1, length - len(prefix))
        used = set(Account.objects.filter(company=company, numero__startswith=prefix).values_list("numero", flat=True))
        n = 1
        while f"{prefix}{str(n).zfill(width)}" in used:
            n += 1
        return Response({"numero": f"{prefix}{str(n).zfill(width)}"})

    def perform_create(self, serializer):
        account = serializer.save(company=self.get_company())
        log_action(request=self.request, company=account.company, action="compte.creation",
                   instance=account, new=snapshot(account, ACCOUNT_FIELDS))

    def perform_update(self, serializer):
        before = snapshot(serializer.instance, ACCOUNT_FIELDS)
        account = serializer.save()
        old, new = diff(before, snapshot(account, ACCOUNT_FIELDS))
        if new:
            log_action(request=self.request, company=account.company, action="compte.modification",
                       instance=account, old=old, new=new)

    @action(detail=True, methods=["post"])
    def desactiver(self, request, pk=None):
        account = self.get_object()
        if account.auxiliaires.filter(est_actif=True).exists():
            return Response({"detail": "Ce compte collectif possède des comptes auxiliaires actifs. "
                                       "Désactivez-les d'abord."}, status=400)
        account.est_actif = False
        account.save(update_fields=["est_actif", "updated_at"])
        log_action(request=request, company=account.company, action="compte.desactivation",
                   instance=account, old={"est_actif": True}, new={"est_actif": False},
                   reason=request.data.get("motif", ""))
        return Response(self.get_serializer(self.get_queryset().get(pk=account.pk)).data)

    @action(detail=True, methods=["post"])
    def reactiver(self, request, pk=None):
        account = self.get_object()
        account.est_actif = True
        account.save(update_fields=["est_actif", "updated_at"])
        log_action(request=request, company=account.company, action="compte.reactivation",
                   instance=account, old={"est_actif": False}, new={"est_actif": True})
        return Response(self.get_serializer(self.get_queryset().get(pk=account.pk)).data)

    @action(detail=False, methods=["get"])
    def collectifs(self, request):
        """Comptes collectifs actifs (pour rattacher des auxiliaires)."""
        qs = (Account.objects.filter(company=self.get_company(), type_compte=Account.GENERAL, est_actif=True)
              .exclude(type_collectif="").order_by("numero"))
        return Response([{"id": a.id, "numero": a.numero, "libelle": a.libelle,
                          "type_collectif": a.type_collectif} for a in qs])

    @action(detail=False, methods=["get"])
    def resume(self, request):
        """Effectifs du plan par classe et par type (tableau de bord / écran plan)."""
        qs = Account.objects.filter(company=self.get_company())
        par_classe = {c: 0 for c in CLASSES}
        for row in qs.filter(type_compte=Account.GENERAL).values("classe").annotate(n=Count("id")):
            par_classe[row["classe"]] = row["n"]
        return Response({
            "classes": [{"classe": c, "libelle": l, "nb": par_classe.get(c, 0)} for c, l in CLASSES.items()],
            "generaux": qs.filter(type_compte=Account.GENERAL).count(),
            "auxiliaires": qs.filter(type_compte=Account.AUXILIAIRE).count(),
            "inactifs": qs.filter(est_actif=False).count(),
        })

    @action(detail=False, methods=["post"])
    def initialiser(self, request):
        """Ajoute au plan de la société les comptes du référentiel qui manquent."""
        company = self.get_company()
        classes = [c for c in (request.data.get("classes") or []) if c in CLASSES]
        created = init_chart_from_reference(company, classes or None)
        log_action(request=request, company=company, action="plan.initialisation", instance=company,
                   new={"comptes_crees": created, "classes": classes or "toutes"})
        return Response({"comptes_crees": created})
