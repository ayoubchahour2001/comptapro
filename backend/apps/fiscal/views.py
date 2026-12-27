from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.audit.services import diff, log_action
from apps.core.mixins import CompanyScopedMixin

from . import services
from .models import FiscalPeriod, FiscalYear, SavedPeriod


class FiscalPeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalPeriod
        fields = ["id", "numero", "libelle", "date_debut", "date_fin", "est_verrouillee"]


class FiscalYearSerializer(serializers.ModelSerializer):
    statut_label = serializers.CharField(source="get_statut_display", read_only=True)
    cloture_par_nom = serializers.CharField(source="cloture_par.full_name", read_only=True, default=None)
    periods = FiscalPeriodSerializer(many=True, read_only=True)
    nb_mois = serializers.SerializerMethodField()

    class Meta:
        model = FiscalYear
        fields = ["id", "code", "libelle", "date_debut", "date_fin", "statut", "statut_label",
                  "cloture_le", "cloture_par_nom", "created_at", "nb_mois", "periods"]
        read_only_fields = ["statut", "cloture_le", "created_at"]

    def get_nb_mois(self, obj):
        return len(obj.periods.all())


class FiscalYearViewSet(CompanyScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                        viewsets.GenericViewSet):
    queryset = FiscalYear.objects.prefetch_related("periods").select_related("cloture_par")
    serializer_class = FiscalYearSerializer
    pagination_class = None
    permission_map = {
        "list": "exercice.consulter", "retrieve": "exercice.consulter",
        "create": "exercice.creer", "partial_update": "exercice.modifier",
        "cloturer": "exercice.cloturer", "rouvrir": "exercice.rouvrir",
        "suggestion": "exercice.consulter",
    }

    def _dates(self, fy):
        return {"code": fy.code, "libelle": fy.libelle,
                "date_debut": fy.date_debut.isoformat(), "date_fin": fy.date_fin.isoformat()}

    def create(self, request):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        fy = services.create_fiscal_year(company=self.get_company(), user=request.user, **{
            k: s.validated_data[k] for k in ("code", "date_debut", "date_fin")
        }, libelle=s.validated_data.get("libelle", ""))
        log_action(request=request, company=fy.company, action="exercice.creation",
                   instance=fy, new=self._dates(fy))
        return Response(self.get_serializer(fy).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        fy = self.get_object()
        s = self.get_serializer(fy, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        before = self._dates(fy)
        fy = services.update_fiscal_year(fy, **s.validated_data)
        old, new = diff(before, self._dates(fy))
        if new:
            log_action(request=request, company=fy.company, action="exercice.modification",
                       instance=fy, old=old, new=new)
        fy = self.get_queryset().get(pk=fy.pk)
        return Response(self.get_serializer(fy).data)

    @action(detail=True, methods=["post"])
    def cloturer(self, request, pk=None):
        fy = services.close_fiscal_year(self.get_object(), user=request.user)
        an = getattr(fy, "anouveaux", None)
        log_action(request=request, company=fy.company, action="exercice.cloture", instance=fy,
                   old={"statut": "ouvert"}, new={"statut": "cloture",
                                                  "a_nouveaux": f"{an.fiscal_year.code} / {an.numero_piece}" if an else "aucun"})
        data = self.get_serializer(self.get_queryset().get(pk=fy.pk)).data
        data["anouveaux"] = ({"exercice": an.fiscal_year.code, "piece": an.numero_piece, "total": str(an.total),
                              "lignes": an.lignes.count()} if an else None)
        return Response(data)

    @action(detail=True, methods=["post"])
    def rouvrir(self, request, pk=None):
        motif = (request.data.get("motif") or "").strip()
        fy = services.reopen_fiscal_year(self.get_object(), user=request.user, motif=motif)
        log_action(request=request, company=fy.company, action="exercice.reouverture", instance=fy,
                   old={"statut": "cloture"}, new={"statut": "ouvert"}, reason=motif)
        return Response(self.get_serializer(self.get_queryset().get(pk=fy.pk)).data)

    @action(detail=False, methods=["get"])
    def suggestion(self, request):
        """Propose code et dates du prochain exercice."""
        company = self.get_company()
        import datetime
        if request.query_params.get("sens") == "anterieur":
            first = FiscalYear.objects.filter(company=company).order_by("date_debut").first()
            if first:
                fin = first.date_debut - datetime.timedelta(days=1)
                debut = services.add_months(fin + datetime.timedelta(days=1), -12)
                code = str(fin.year) if debut.year == fin.year else f"{debut.year}-{fin.year}"
                return Response({"code": code, "date_debut": debut, "date_fin": fin})
        last = FiscalYear.objects.filter(company=company).order_by("-date_fin").first()
        if last:
            debut = last.date_fin + datetime.timedelta(days=1)
            fin = services.add_months(debut, 12) - datetime.timedelta(days=1)
        else:
            debut, fin = services.default_bounds(company, datetime.date.today().year)
        code = str(fin.year) if debut.year == fin.year else f"{debut.year}-{fin.year}"
        return Response({"code": code, "date_debut": debut, "date_fin": fin})


class SavedPeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedPeriod
        fields = ["id", "nom", "date_debut", "date_fin"]

    def validate(self, attrs):
        if attrs["date_fin"] < attrs["date_debut"]:
            raise serializers.ValidationError({"date_fin": "La date de fin précède la date de début."})
        return attrs


class SavedPeriodViewSet(CompanyScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin,
                         mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Périodes personnalisées mémorisées par l'utilisateur connecté (§7.4)."""

    queryset = SavedPeriod.objects.all()
    serializer_class = SavedPeriodSerializer
    pagination_class = None
    permission_map = {"*": "exercice.consulter"}

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)

    def perform_create(self, serializer):
        company = self.get_company()
        if SavedPeriod.objects.filter(user=self.request.user, company=company,
                                      nom=serializer.validated_data["nom"]).exists():
            raise serializers.ValidationError({"nom": "Une période porte déjà ce nom."})
        serializer.save(user=self.request.user, company=company)
