import datetime

from django.db.models import Count, Q, Sum
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.services import diff, log_action, snapshot
from apps.chart.models import Account
from apps.core.mixins import CompanyScopedMixin

from . import services
from .models import ZERO, Ecriture, Journal, LigneEcriture

JOURNAL_FIELDS = ["code", "libelle", "type_journal", "compte_contrepartie", "est_actif"]


# ---------------------------------------------------------------- Journaux

class JournalSerializer(serializers.ModelSerializer):
    type_label = serializers.CharField(source="get_type_journal_display", read_only=True)
    compte_contrepartie_numero = serializers.CharField(source="compte_contrepartie.numero", read_only=True, default=None)
    nb_ecritures = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Journal
        fields = ["id", "code", "libelle", "type_journal", "type_label", "compte_contrepartie",
                  "compte_contrepartie_numero", "est_actif", "nb_ecritures"]

    def validate_code(self, value):
        value = value.strip().upper()
        if not value.isalnum():
            raise serializers.ValidationError("Lettres et chiffres uniquement.")
        company = self.context["company"]
        qs = Journal.objects.filter(company=company, code=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"Le code {value} est déjà utilisé.")
        return value

    def validate_compte_contrepartie(self, value):
        if value is not None and (value.company_id != self.context["company"].id or value.classe != "5"):
            raise serializers.ValidationError("Choisir un compte de trésorerie (classe 5) de la société.")
        return value


class JournalViewSet(CompanyScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                     mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    queryset = Journal.objects.select_related("compte_contrepartie")
    serializer_class = JournalSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    permission_map = {"list": "ecriture.consulter", "retrieve": "ecriture.consulter", "*": "journal.gerer"}

    def get_queryset(self):
        qs = super().get_queryset().annotate(nb_ecritures=Count("ecritures"))
        if self.request.query_params.get("actif") in ("1", "true"):
            qs = qs.filter(est_actif=True)
        return qs.order_by("code")

    def perform_create(self, serializer):
        j = serializer.save(company=self.get_company())
        log_action(request=self.request, company=j.company, action="journal.creation", instance=j,
                   new=snapshot(j, JOURNAL_FIELDS))

    def perform_update(self, serializer):
        before = snapshot(serializer.instance, JOURNAL_FIELDS)
        j = serializer.save()
        old, new = diff(before, snapshot(j, JOURNAL_FIELDS))
        if new:
            log_action(request=self.request, company=j.company, action="journal.modification", instance=j,
                       old=old, new=new)


# ---------------------------------------------------------------- Écritures

class LigneSerializer(serializers.ModelSerializer):
    compte_numero = serializers.CharField(source="compte.numero", read_only=True)
    compte_libelle = serializers.CharField(source="compte.libelle", read_only=True)
    aux_numero = serializers.CharField(source="compte_auxiliaire.numero", read_only=True, default=None)
    aux_libelle = serializers.CharField(source="compte_auxiliaire.libelle", read_only=True, default=None)

    class Meta:
        model = LigneEcriture
        fields = ["id", "ordre", "compte", "compte_numero", "compte_libelle", "compte_auxiliaire",
                  "aux_numero", "aux_libelle", "libelle", "piece", "debit", "credit", "echeance", "lettrage"]


class EcritureSerializer(serializers.ModelSerializer):
    journal_code = serializers.CharField(source="journal.code", read_only=True)
    statut_label = serializers.CharField(source="get_statut_display", read_only=True)
    source_label = serializers.CharField(source="get_source_display", read_only=True)
    fiscal_year_code = serializers.CharField(source="fiscal_year.code", read_only=True)
    fiscal_year_cloture = serializers.BooleanField(source="fiscal_year.est_cloture", read_only=True)
    created_by_nom = serializers.CharField(source="created_by.full_name", read_only=True, default=None)
    validated_by_nom = serializers.CharField(source="validated_by.full_name", read_only=True, default=None)
    lignes = LigneSerializer(many=True, read_only=True)

    class Meta:
        model = Ecriture
        fields = ["id", "journal", "journal_code", "date", "numero_piece", "reference", "libelle", "statut",
                  "statut_label", "source", "source_label", "total", "fiscal_year", "fiscal_year_code",
                  "fiscal_year_cloture", "extourne_de", "created_at", "created_by_nom", "validated_at",
                  "validated_by_nom", "lignes"]


class EcritureInput(serializers.Serializer):
    journal = serializers.IntegerField()
    date = serializers.DateField()
    numero_piece = serializers.CharField(max_length=30, allow_blank=True)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    libelle = serializers.CharField(max_length=200, required=False, allow_blank=True)
    valider = serializers.BooleanField(required=False, default=False)
    lignes = serializers.ListField(child=serializers.DictField(), allow_empty=True)

    def validate_lignes(self, value):
        for raw in value:
            if raw.get("echeance"):
                try:
                    raw["echeance"] = datetime.date.fromisoformat(str(raw["echeance"])[:10])
                except ValueError:
                    raise serializers.ValidationError("Date d'échéance invalide.")
        return value


def _filter_ecritures(qs, p, prefix=""):
    """Filtres communs écritures / lignes (§9)."""
    f = lambda name: f"{prefix}{name}"  # noqa: E731
    if p.get("journal"):
        qs = qs.filter(**{f("journal_id__in"): [int(x) for x in str(p["journal"]).split(",") if x.isdigit()]})
    if p.get("fiscal_year"):
        qs = qs.filter(**{f("fiscal_year_id"): p["fiscal_year"]})
    if p.get("date_debut"):
        qs = qs.filter(**{f("date__gte"): p["date_debut"]})
    if p.get("date_fin"):
        qs = qs.filter(**{f("date__lte"): p["date_fin"]})
    if p.get("statut"):
        qs = qs.filter(**{f("statut"): p["statut"]})
    if p.get("piece"):
        qs = qs.filter(**{f("numero_piece__icontains"): p["piece"]})
    return qs


class EcritureViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    queryset = Ecriture.objects.select_related("journal", "fiscal_year", "created_by", "validated_by")
    serializer_class = EcritureSerializer
    http_method_names = ["get", "post", "put", "delete", "head", "options"]
    permission_map = {
        "list": "ecriture.consulter", "retrieve": "ecriture.consulter", "prochaine_piece": "ecriture.consulter",
        "create": "ecriture.saisir", "update": "ecriture.saisir", "destroy": "ecriture.supprimer",
        "valider": "ecriture.valider", "extourner": "ecriture.valider", "comptes": "ecriture.consulter",
    }

    def get_queryset(self):
        qs = super().get_queryset().prefetch_related("lignes__compte", "lignes__compte_auxiliaire")
        return _filter_ecritures(qs, self.request.query_params)

    def _save(self, request, instance=None):
        s = EcritureInput(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        company = self.get_company()
        if d.get("valider") and not self.request.user.is_superuser:
            from apps.core.permissions import has_perm
            if not has_perm(request.user, company, "ecriture.valider"):
                raise ValidationError({"detail": "Vous n'avez pas le droit de valider des écritures."})
        journal = Journal.objects.filter(company=company, pk=d["journal"]).first()
        before = None
        if instance is not None:
            before = self._snap(instance)
        e, warnings = services.save_ecriture(
            company=company, user=request.user, journal=journal, date=d["date"],
            numero_piece=d["numero_piece"], reference=d.get("reference", ""), libelle=d.get("libelle", ""),
            lignes=d["lignes"], instance=instance, valider=d.get("valider", False),
        )
        after = self._snap(e)
        if before is None:
            log_action(request=request, company=company, action="ecriture.creation", instance=e, new=after)
        else:
            old, new = diff(before, after)
            log_action(request=request, company=company, action="ecriture.modification", instance=e, old=old, new=new)
        if d.get("valider"):
            log_action(request=request, company=company, action="ecriture.validation", instance=e)
        data = EcritureSerializer(self.get_queryset().get(pk=e.pk)).data
        data["avertissements"] = warnings
        return data

    @staticmethod
    def _snap(e):
        return {
            "journal": e.journal.code, "date": e.date.isoformat(), "numero_piece": e.numero_piece,
            "libelle": e.libelle, "total": str(e.total),
            "lignes": [f"{l.compte.numero}{'/' + l.compte_auxiliaire.numero if l.compte_auxiliaire else ''} "
                       f"D{l.debit} C{l.credit}" for l in e.lignes.select_related("compte", "compte_auxiliaire")],
        }

    def create(self, request):
        return Response(self._save(request), status=status.HTTP_201_CREATED)

    def update(self, request, pk=None):
        return Response(self._save(request, instance=self.get_object()))

    def destroy(self, request, pk=None):
        e = self.get_object()
        if e.statut == Ecriture.VALIDEE:
            raise ValidationError({"detail": "Une écriture validée ne peut pas être supprimée. Utilisez l'extourne."})
        if e.fiscal_year.est_cloture:
            raise ValidationError({"detail": "Exercice clôturé."})
        log_action(request=request, company=e.company, action="ecriture.suppression", instance=e, old=self._snap(e))
        e.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"])
    def valider(self, request):
        ids = [int(i) for i in request.data.get("ids", []) if str(i).isdigit()]
        done = services.valider_ecritures(self.get_company(), ids, request.user)
        for e in done:
            log_action(request=request, company=e.company, action="ecriture.validation", instance=e)
        return Response({"validees": len(done)})

    @action(detail=True, methods=["post"])
    def extourner(self, request, pk=None):
        e = self.get_object()
        try:
            date = datetime.date.fromisoformat(request.data.get("date") or "")
        except ValueError:
            raise ValidationError({"date": "Date d'extourne invalide."})
        new, _ = services.extourner(e, user=request.user, date=date, libelle=request.data.get("libelle", ""))
        log_action(request=request, company=e.company, action="ecriture.extourne", instance=new,
                   new={"extourne_de": str(e)}, reason=request.data.get("motif", ""))
        return Response(EcritureSerializer(self.get_queryset().get(pk=new.pk)).data, status=201)

    @action(detail=False, methods=["get"], url_path="prochaine-piece")
    def prochaine_piece(self, request):
        company = self.get_company()
        journal = Journal.objects.filter(company=company, pk=request.query_params.get("journal")).first()
        date = request.query_params.get("date")
        fy = services.fiscal_year_for(company, datetime.date.fromisoformat(date)) if date else None
        if journal is None or fy is None:
            return Response({"numero_piece": ""})
        return Response({"numero_piece": services.prochaine_piece(company, journal, fy)})

    @action(detail=False, methods=["get"])
    def comptes(self, request):
        """Liste compacte des comptes utilisables en saisie (généraux et tiers actifs)."""
        from django.db.models import Exists, OuterRef
        qs = (Account.objects.filter(company=self.get_company(), est_actif=True)
              .annotate(mvt=Exists(LigneEcriture.objects.filter(compte=OuterRef("pk")))
                        , mvt_aux=Exists(LigneEcriture.objects.filter(compte_auxiliaire=OuterRef("pk"))))
              .select_related("compte_collectif").order_by("type_compte", "numero"))
        return Response([{
            "id": a.id, "numero": a.numero, "libelle": a.libelle, "type": a.type_compte,
            "collectif": a.type_collectif, "compte_collectif": a.compte_collectif_id,
            "mouvemente": a.mvt or a.mvt_aux,
        } for a in qs])


# ---------------------------------------------------------------- Consultation ligne à ligne

class LigneConsultationSerializer(serializers.ModelSerializer):
    ecriture_id = serializers.IntegerField(source="ecriture.id")
    date = serializers.DateField(source="ecriture.date")
    journal_code = serializers.CharField(source="ecriture.journal.code")
    numero_piece = serializers.CharField(source="ecriture.numero_piece")
    reference = serializers.CharField(source="ecriture.reference")
    statut = serializers.CharField(source="ecriture.statut")
    compte_numero = serializers.CharField(source="compte.numero")
    compte_libelle = serializers.CharField(source="compte.libelle")
    aux_numero = serializers.CharField(source="compte_auxiliaire.numero", default=None)
    aux_libelle = serializers.CharField(source="compte_auxiliaire.libelle", default=None)
    exercice = serializers.CharField(source="ecriture.fiscal_year.code")

    class Meta:
        model = LigneEcriture
        fields = ["id", "ecriture_id", "date", "journal_code", "numero_piece", "piece", "reference", "statut",
                  "exercice", "compte_numero", "compte_libelle", "aux_numero", "aux_libelle", "libelle", "debit",
                  "credit", "lettrage", "date_lettrage", "echeance", "compte_id", "compte_auxiliaire_id"]


class LigneViewSet(CompanyScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Consultation des journaux ligne à ligne, avec recherche (§7.3, §7.5, §9)."""

    queryset = LigneEcriture.objects.select_related(
        "ecriture__journal", "ecriture__fiscal_year", "compte", "compte_auxiliaire").order_by(
        "ecriture__date", "ecriture__journal__code", "ecriture__numero_piece", "ecriture_id", "ordre")
    serializer_class = LigneConsultationSerializer
    permission_map = {"*": "ecriture.consulter", "lettrer": "ecriture.lettrer", "delettrer": "ecriture.lettrer",
                      "lettrage_auto": "ecriture.lettrer"}

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        qs = _filter_ecritures(qs, p, prefix="ecriture__")
        if p.get("lettre") == "oui":
            qs = qs.exclude(lettrage="")
        elif p.get("lettre") == "non":
            qs = qs.filter(lettrage="")
        if p.get("compte"):
            c = p["compte"].strip().upper().replace(" ", "")
            qs = qs.filter(Q(compte__numero__startswith=c) | Q(compte_auxiliaire__numero__startswith=c))
        if p.get("compte_id"):
            cid = int(p["compte_id"])
            qs = qs.filter(Q(compte_id=cid) | Q(compte_auxiliaire_id=cid))
        if p.get("libelle"):
            t = p["libelle"].strip()
            qs = qs.filter(Q(libelle__icontains=t) | Q(ecriture__libelle__icontains=t)
                           | Q(compte_auxiliaire__libelle__icontains=t) | Q(ecriture__reference__icontains=t))
        if p.get("montant"):
            try:
                m = services.to_decimal(p["montant"])
                qs = qs.filter(Q(debit=m) | Q(credit=m))
            except ValueError:
                raise ValidationError({"montant": "Montant invalide."})
        if p.get("sens") == "debit":
            qs = qs.filter(debit__gt=0)
        elif p.get("sens") == "credit":
            qs = qs.filter(credit__gt=0)
        if p.get("lettrage"):
            qs = qs.filter(lettrage__iexact=p["lettrage"])
        return qs

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        totals = qs.aggregate(debit=Sum("debit"), credit=Sum("credit"))
        page = self.paginate_queryset(qs)
        resp = self.get_paginated_response(self.get_serializer(page, many=True).data)
        resp.data["total_debit"] = totals["debit"] or ZERO
        resp.data["total_credit"] = totals["credit"] or ZERO
        resp.data["brouillards"] = (Ecriture.objects.filter(company=self.get_company(), statut=Ecriture.BROUILLARD)
                                    .filter(pk__in=qs.values("ecriture_id")).count())
        return resp

    @action(detail=False, methods=["post"])
    def lettrer(self, request):
        from . import lettrage
        company = self.get_company()
        r = lettrage.lettrer(company, request.data.get("lignes") or [], partiel=bool(request.data.get("partiel")))
        log_action(request=request, company=company, action="ecriture.lettrage", new={"code": r["code"], "lignes": r["lignes"]})
        return Response(r)

    @action(detail=False, methods=["post"], url_path="lettrage-auto")
    def lettrage_auto(self, request):
        from . import lettrage
        company = self.get_company()
        acc = Account.objects.filter(company=company, pk=request.data.get("compte")).first()
        if acc is None:
            raise ValidationError({"compte": "Compte introuvable."})
        r = lettrage.lettrage_auto(company, lettrage.cle_compte(acc))
        log_action(request=request, company=company, action="ecriture.lettrage", new={"auto": acc.numero, **r})
        return Response(r)

    @action(detail=False, methods=["post"])
    def delettrer(self, request):
        from . import lettrage
        company = self.get_company()
        r = lettrage.delettrer(company, request.data.get("lignes") or [])
        log_action(request=request, company=company, action="ecriture.delettrage", new=r)
        return Response(r)

    @action(detail=False, methods=["get"])
    def exporter(self, request):
        """Résultat de la recherche d'écritures en Excel ou PDF (même filtres que la liste)."""
        from apps.etats import rendu
        company = self.get_company()
        qs = self.filter_queryset(self.get_queryset())[:20000]
        p = request.query_params
        crit = []
        for k, lab in (("compte", "Compte"), ("montant", "Montant"), ("libelle", "Libellé"),
                       ("date_debut", "Du"), ("date_fin", "Au")):
            if p.get(k):
                crit.append(f"{lab} : {p[k]}")
        headers = ["Date", "Jnl", "Pièce", "Compte", "Libellé", "Débit", "Crédit"]
        rows, td, tc = [], ZERO, ZERO
        for l in qs:
            e = l.ecriture
            compte = l.compte_auxiliaire.numero if l.compte_auxiliaire_id else l.compte.numero
            rows.append([e.date.strftime("%d/%m/%Y"), e.journal.code, l.piece or e.numero_piece, compte,
                         l.libelle or e.libelle, l.debit or "", l.credit or ""])
            td += l.debit
            tc += l.credit
        rows.append(["", "", "", "", f"Total ({len(rows)} ligne(s))", td, tc])
        titre = "Recherche d'écritures"
        entete = [f"<b>{company.raison_sociale}</b>", " · ".join(crit) or "Toutes les écritures",
                  f"Montants en {company.devise}"]
        log_action(request=request, company=company, action="etat.export",
                   new={"etat": titre, "format": p.get("export", "xlsx")})
        if p.get("export") == "pdf":
            return rendu.send(rendu.pdf(titre, entete, headers, rows, [18, 9, 22, 22, 64, 22, 22], [5, 6],
                                        [len(rows) - 1]), "recherche_ecritures.pdf")
        import re
        wb = rendu.xlsx(titre, [re.sub(r"<[^>]+>", "", x) for x in entete], headers, rows,
                        [12, 6, 14, 12, 48, 15, 15], [5, 6], [len(rows) - 1])
        return rendu.send_xlsx(wb, "recherche_ecritures.xlsx")


# ---------------------------------------------------------------- Modèles d'import

from .models import ImportModele  # noqa: E402


class ImportModeleSerializer(serializers.ModelSerializer):
    journal_code = serializers.CharField(source="journal.code", read_only=True, default=None)

    class Meta:
        model = ImportModele
        fields = ["id", "nom", "journal", "journal_code", "mapping", "en_tetes", "created_at"]

    def validate_journal(self, value):
        if value is not None and value.company_id != self.context["company"].id:
            raise serializers.ValidationError("Journal invalide.")
        return value

    def validate_nom(self, value):
        qs = ImportModele.objects.filter(company=self.context["company"], nom__iexact=value.strip())
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Un modèle porte déjà ce nom.")
        return value.strip()


class ImportModeleViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    queryset = ImportModele.objects.select_related("journal")
    serializer_class = ImportModeleSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    permission_map = {"*": "ecriture.importer"}

    def perform_create(self, serializer):
        m = serializer.save(company=self.get_company())
        log_action(request=self.request, company=m.company, action="import.modele", instance=m,
                   new={"nom": m.nom, "mapping": m.mapping})
