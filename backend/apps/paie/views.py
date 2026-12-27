import datetime
import io

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_action
from apps.core.mixins import CompanyScopedMixin
from apps.tva.services import jsonable

from . import services
from .models import Salarie


class SalarieSerializer(serializers.ModelSerializer):
    class Meta:
        model = Salarie
        fields = ["id", "matricule", "cin", "cnss", "nom", "prenom", "poste", "date_entree", "date_sortie",
                  "salaire_base", "conges_initial", "notes"]

    def validate_cin(self, v):
        v = v.strip().upper()
        company = self.context["company"]
        qs = Salarie.objects.filter(company=company, cin=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Un salarié avec ce n° de CIN existe déjà.")
        return v

    def validate(self, attrs):
        de = attrs.get("date_entree") or (self.instance.date_entree if self.instance else None)
        ds = attrs.get("date_sortie", self.instance.date_sortie if self.instance else None)
        if de and ds and ds < de:
            raise serializers.ValidationError({"date_sortie": "La date de sortie précède la date d'entrée."})
        return attrs


class SalarieViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    queryset = Salarie.objects.all()
    serializer_class = SalarieSerializer
    pagination_class = None
    permission_map = {"*": "paie.consulter", "create": "paie.gerer", "update": "paie.gerer",
                      "partial_update": "paie.gerer", "destroy": "paie.gerer"}

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "company": self.get_company()}

    def perform_create(self, serializer):
        s = serializer.save(company=self.get_company())
        log_action(request=self.request, company=s.company, action="paie.salarie", instance=s, new={"cin": s.cin})

    def perform_destroy(self, instance):
        if instance.etats.exists():
            raise ValidationError({"detail": "Ce salarié a des états de paie : indiquez plutôt une date de sortie."})
        instance.delete()

    @action(detail=True, methods=["get"])
    def fiche(self, request, pk=None):
        s = self.get_object()
        return Response(jsonable({**SalarieSerializer(s, context={"company": s.company}).data, **services.fiche(s)}))


def _mois(v):
    try:
        y, m = str(v)[:7].split("-")
        return datetime.date(int(y), int(m), 1)
    except (ValueError, TypeError):
        raise ValidationError({"mois": "Mois invalide (AAAA-MM)."})


class EtatPaieView(CompanyScopedMixin, APIView):
    permission_map = {"*": "paie.consulter", "PUT": "paie.gerer"}

    def get(self, request):
        company = self.get_company()
        mois = _mois(request.query_params.get("mois"))
        data = services.etat_mois(company, mois)
        if request.query_params.get("export") == "xlsx":
            return _xlsx(company, data)
        return Response(jsonable(data))

    def put(self, request):
        company = self.get_company()
        mois = _mois(request.data.get("mois"))
        data = services.enregistrer_mois(company, request.user, mois, request.data.get("lignes") or [])
        log_action(request=request, company=company, action="paie.etat", new={"mois": f"{mois:%m/%Y}",
                                                                              "salaries": len(data["lignes"])})
        return Response(jsonable(data), status=status.HTTP_200_OK)


MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre"]


def _xlsx(company, data):
    wb = Workbook()
    ws = wb.active
    m = data["mois"]
    ws.title = f"PAIE {m:%m-%Y}"
    thin = Side(style="thin", color="000000")
    ws["A1"] = f"ÉTAT DES SALAIRES — {MOIS[m.month - 1].upper()} {m.year}"
    ws["A1"].font = Font(name="Times New Roman", bold=True, size=13, underline="single")
    ws["A2"] = f"{company.raison_sociale} — IF {company.identifiant_fiscal or '—'} — CNSS employeur {getattr(company, 'cnss', '') or '—'}"
    head = ["N° CIN", "N° CNSS", "Nom", "Prénom", "Date d'entrée", "Jours travaillés", "Jours d'absence", "Congés pris",
            "Salaire de base", "Primes", "Salaire brut", "Salaire net", "Congés restants"]
    for c, h in enumerate(head, start=1):
        cell = ws.cell(row=4, column=c, value=h)
        cell.font = Font(name="Times New Roman", bold=True)
        cell.fill = PatternFill("solid", fgColor="E6E6E6")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    r = 5
    for l in data["lignes"]:
        vals = [l["cin"], l["cnss"], l["nom"], l["prenom"], l["date_entree"], float(l["jours_travailles"]),
                float(l["jours_absence"]), float(l["jours_conges"]), float(l["salaire_base"]), float(l["primes"]),
                float(l["salaire_brut"]), float(l["salaire_net"]), float(l["conges_restants"])]
        for c, v in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font = Font(name="Times New Roman")
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if c == 5:
                cell.number_format = "DD/MM/YYYY"
            if c >= 9:
                cell.number_format = "#,##0.00"
            if c in (1, 2):
                cell.number_format = "@"
        r += 1
    for c, k in ((10, "primes"), (11, "salaire_brut"), (12, "salaire_net")):
        cell = ws.cell(row=r, column=c, value=float(data["totaux"][k]))
        cell.font, cell.number_format = Font(name="Times New Roman", bold=True), "#,##0.00"
    ws.cell(row=r, column=9, value="TOTAL").font = Font(name="Times New Roman", bold=True)
    for col, w in zip("ABCDEFGHIJKLM", (12, 13, 18, 18, 12, 10, 10, 10, 13, 11, 13, 13, 10)):
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="etat_salaires_{m:%Y_%m}.xlsx"'
    return resp
