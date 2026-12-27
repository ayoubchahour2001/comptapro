import datetime
from decimal import Decimal

from django.db.models import Q
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_action
from apps.core.mixins import CompanyScopedMixin
from apps.core.permissions import has_perm
from apps.fiscal.models import FiscalYear

from . import exports, services
from .models import DeclarationDelais, DeclarationTVA, Facture


class FactureLigneSerializer(serializers.Serializer):
    compte = serializers.IntegerField(source="compte_id")
    compte_numero = serializers.CharField(source="compte.numero")
    compte_libelle = serializers.CharField(source="compte.libelle")
    libelle = serializers.CharField()
    montant_ht = serializers.DecimalField(max_digits=16, decimal_places=2)
    taux_tva = serializers.DecimalField(max_digits=5, decimal_places=2)
    montant_tva = serializers.DecimalField(max_digits=16, decimal_places=2)


class FactureSerializer(serializers.ModelSerializer):
    tiers_numero = serializers.CharField(source="tiers.numero", read_only=True)
    tiers_libelle = serializers.CharField(source="tiers.libelle", read_only=True)
    tiers_ice = serializers.CharField(source="tiers.ice", read_only=True)
    journal_code = serializers.CharField(source="journal.code", read_only=True)
    ecriture_statut = serializers.CharField(source="ecriture.statut", read_only=True, default=None)
    mode_paiement_label = serializers.CharField(source="get_mode_paiement_display", read_only=True)
    lignes = FactureLigneSerializer(many=True, read_only=True)

    class Meta:
        model = Facture
        fields = ["id", "type_facture", "numero", "date", "echeance", "tiers", "tiers_numero", "tiers_libelle",
                  "tiers_ice", "libelle", "journal", "journal_code", "ecriture", "ecriture_statut", "total_ht",
                  "total_tva", "total_ttc", "date_paiement", "mode_paiement", "mode_paiement_label",
                  "ecriture_reglement", "lignes", "created_at"]


def _date(v, name):
    try:
        return datetime.date.fromisoformat(str(v))
    except (TypeError, ValueError):
        raise ValidationError({name: "Date invalide (AAAA-MM-JJ)."})


class FactureViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    queryset = Facture.objects.select_related("tiers", "journal", "ecriture").prefetch_related("lignes__compte")
    serializer_class = FactureSerializer
    permission_map = {"*": "tva.consulter", "create": "tva.saisir", "update": "tva.saisir",
                      "partial_update": "tva.saisir", "destroy": "tva.saisir", "regler": "tva.saisir",
                      "annuler_reglement": "tva.saisir", "modes": "tva.consulter"}

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("type"):
            qs = qs.filter(type_facture=p["type"])
        if p.get("date_debut"):
            qs = qs.filter(date__gte=p["date_debut"])
        if p.get("date_fin"):
            qs = qs.filter(date__lte=p["date_fin"])
        if p.get("paiement") == "payee":
            qs = qs.filter(date_paiement__isnull=False)
        elif p.get("paiement") == "non_payee":
            qs = qs.filter(date_paiement__isnull=True)
        if p.get("montant"):
            from apps.ledger.services import to_decimal
            try:
                m = to_decimal(p["montant"])
            except ValueError:
                raise ValidationError({"montant": "Montant invalide."})
            qs = qs.filter(Q(total_ttc=m) | Q(total_ht=m) | Q(total_tva=m))
        if p.get("date"):
            qs = qs.filter(date=_date(p["date"], "date"))
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(Q(numero__icontains=q) | Q(tiers__libelle__icontains=q) | Q(libelle__icontains=q)
                           | Q(tiers__numero__istartswith=q))
        return qs

    def create(self, request):
        f, warnings = services.enregistrer_facture(self.get_company(), request.user, request.data)
        log_action(request=request, company=f.company, action="facture.creation", instance=f,
                   new={"numero": f.numero, "type": f.type_facture, "ttc": str(f.total_ttc)})
        return Response({**FactureSerializer(f).data, "avertissements": warnings}, status=status.HTTP_201_CREATED)

    def update(self, request, pk=None, partial=False):
        f = self.get_object()
        old = {"numero": f.numero, "ttc": str(f.total_ttc)}
        f, warnings = services.enregistrer_facture(self.get_company(), request.user,
                                                   {**request.data, "type_facture": f.type_facture}, instance=f)
        log_action(request=request, company=f.company, action="facture.modification", instance=f, old=old,
                   new={"numero": f.numero, "ttc": str(f.total_ttc)})
        return Response({**FactureSerializer(f).data, "avertissements": warnings})

    def partial_update(self, request, pk=None):
        return self.update(request, pk, partial=True)

    def destroy(self, request, pk=None):
        f = self.get_object()
        log_action(request=request, company=f.company, action="facture.suppression", instance=f,
                   old={"numero": f.numero, "ttc": str(f.total_ttc)})
        services.supprimer_facture(f)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def regler(self, request, pk=None):
        f = services.regler_facture(self.get_object(), request.user, date=request.data.get("date"),
                                    mode=request.data.get("mode"),
                                    comptabiliser=request.data.get("comptabiliser", True) not in (False, "0", "false"),
                                    journal_id=request.data.get("journal") or None)
        log_action(request=request, company=f.company, action="facture.reglement", instance=f,
                   new={"date": str(f.date_paiement), "mode": f.mode_paiement})
        return Response(FactureSerializer(f).data)

    @action(detail=True, methods=["post"], url_path="annuler-reglement")
    def annuler_reglement(self, request, pk=None):
        f = services.annuler_reglement(self.get_object())
        log_action(request=request, company=f.company, action="facture.reglement_annule", instance=f)
        return Response(FactureSerializer(f).data)

    @action(detail=False, methods=["get"])
    def modes(self, request):
        return Response([{"code": c, "label": l} for c, l in Facture.MODES_PAIEMENT])


class DeclarationSerializer(serializers.ModelSerializer):
    ecriture_statut = serializers.CharField(source="ecriture.statut", read_only=True, default=None)
    ecriture_piece = serializers.CharField(source="ecriture.numero_piece", read_only=True, default=None)

    class Meta:
        model = DeclarationTVA
        fields = ["id", "periodicite", "mode", "debut", "fin", "statut", "tva_collectee", "tva_deductible",
                  "credit_anterieur", "tva_due", "credit_reporter", "donnees", "ecriture", "ecriture_statut",
                  "ecriture_piece", "date_depot", "reference_depot", "updated_at"]


class PeriodesView(CompanyScopedMixin, APIView):
    """Périodes de l'exercice (mois ou trimestres) avec le calcul ou la déclaration enregistrée."""
    permission_map = {"*": "tva.consulter"}

    def get(self, request):
        company = self.get_company()
        fy = FiscalYear.objects.filter(company=company, pk=request.query_params.get("fiscal_year")).first()
        if fy is None:
            raise ValidationError({"fiscal_year": "Exercice invalide."})
        per = request.query_params.get("periodicite") or (
            DeclarationTVA.TRIMESTRIELLE if company.regime_tva == "trimestrielle" else DeclarationTVA.MENSUELLE)
        mode = request.query_params.get("mode") or DeclarationTVA.ENCAISSEMENTS
        decl = {(d.debut, d.fin): d for d in DeclarationTVA.objects.filter(company=company, debut__gte=fy.date_debut,
                                                                           fin__lte=fy.date_fin)}
        out = []
        for p in services.periodes(fy, per):
            d = decl.get((p["debut"], p["fin"]))
            if d is not None and d.statut != DeclarationTVA.BROUILLON:
                row = {"collectee": d.tva_collectee, "deductible": d.tva_deductible, "credit_anterieur": d.credit_anterieur,
                       "tva_due": d.tva_due, "credit_reporter": d.credit_reporter}
            else:
                c = services.calculer(company, p["debut"], p["fin"], d.mode if d else mode, per,
                                      edits=d.releve_edits if d else None)
                row = {"collectee": c["collectee"]["total"], "deductible": c["deductible"]["total"],
                       "credit_anterieur": c["credit_anterieur"], "tva_due": c["tva_due"],
                       "credit_reporter": c["credit_reporter"]}
            out.append({**p, **row, "declaration": d.id if d else None, "statut": d.statut if d else None,
                        "mode": d.mode if d else mode, "ecriture": d.ecriture_id if d else None})
        return Response({"periodicite": per, "mode": mode, "periodes": out,
                         "assujetti": company.assujetti_tva, "regime_societe": company.regime_tva})


class CalculView(CompanyScopedMixin, APIView):
    permission_map = {"*": "tva.consulter"}

    def get(self, request):
        company = self.get_company()
        p = request.query_params
        debut, fin = _date(p.get("debut"), "debut"), _date(p.get("fin"), "fin")
        mode = p.get("mode") or DeclarationTVA.ENCAISSEMENTS
        d = DeclarationTVA.objects.filter(company=company, debut=debut, fin=fin).first()
        data = services.calculer(company, debut, fin, mode, p.get("periodicite") or (d.periodicite if d else None),
                                 edits=d.releve_edits if d else None)
        if p.get("export") in ("xlsx", "pdf"):
            return exports.envoyer(company, data, p["export"], statut="calcul")
        if p.get("export") == "edi":
            return _edi(company, data, p.get("forcer") in ("1", "true"), p.get("controle") in ("1", "true"))
        return Response(services.jsonable(data))


def _edi(company, data, forcer, controle=False):
    erreurs, avert = exports.controles_edi(company, services.jsonable(data))
    if controle:
        return Response({"erreurs": erreurs, "avertissements": avert,
                         "lignes": len(data["deductible"]["releve"])})
    if erreurs or (avert and not forcer):
        return Response({"erreurs": erreurs, "avertissements": avert}, status=status.HTTP_409_CONFLICT)
    return exports.zip_releve(company, data)


class ReleveView(CompanyScopedMixin, APIView):
    """Enregistre les corrections du relevé des déductions (désignation, prorata, régime) sur la déclaration."""
    permission_map = {"*": "tva.saisir"}

    def post(self, request):
        company = self.get_company()
        debut, fin = _date(request.data.get("debut"), "debut"), _date(request.data.get("fin"), "fin")
        d = DeclarationTVA.objects.filter(company=company, debut=debut, fin=fin).first()
        if d is not None and d.statut != DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Déclaration validée : rouvrez-la pour modifier le relevé."})
        if d is None:
            d = DeclarationTVA(company=company, debut=debut, fin=fin,
                               periodicite=request.data.get("periodicite") or DeclarationTVA.MENSUELLE,
                               mode=request.data.get("mode") or DeclarationTVA.ENCAISSEMENTS)
        edits = dict(d.releve_edits or {})
        regime = str(request.data.get("regime") or "")
        if regime in ("1", "2"):
            edits["regime"] = regime
        for cle, v in (request.data.get("lignes") or {}).items():
            if not isinstance(v, dict):
                continue
            cur = dict(edits.get(cle) or {})
            if "designation" in v:
                cur["designation"] = str(v["designation"])[:250]
            if "prorata" in v:
                try:
                    pr = services.to_decimal(v["prorata"])
                except ValueError:
                    raise ValidationError({"prorata": f"Prorata invalide : {v['prorata']}"})
                if pr <= 0 or pr > 100:
                    raise ValidationError({"prorata": "Le prorata est compris entre 1 et 100."})
                cur["prorata"] = format(pr.normalize(), "f")
            edits[cle] = cur
        d.releve_edits = edits
        c = services.calculer(company, debut, fin, d.mode, d.periodicite, edits=edits)
        DeclarationViewSet._fill(d, c)
        d.updated_by = request.user
        d.save()
        log_action(request=request, company=company, action="tva.releve", instance=d, new={"lignes": len(edits)})
        return Response({"declaration": d.id, **services.jsonable(c)})


class DeclarationViewSet(CompanyScopedMixin, viewsets.ModelViewSet):
    queryset = DeclarationTVA.objects.select_related("ecriture")
    serializer_class = DeclarationSerializer
    http_method_names = ["get", "post", "delete"]
    permission_map = {"*": "tva.consulter", "create": "tva.saisir", "destroy": "tva.declarer",
                      "valider": "tva.declarer", "rouvrir": "tva.declarer", "liquider": "tva.declarer",
                      "deposer": "tva.declarer", "exporter": "tva.consulter"}

    def create(self, request):
        """Enregistre (ou recalcule) la déclaration d'une période en brouillon."""
        company = self.get_company()
        debut, fin = _date(request.data.get("debut"), "debut"), _date(request.data.get("fin"), "fin")
        mode = request.data.get("mode") or DeclarationTVA.ENCAISSEMENTS
        per = request.data.get("periodicite") or DeclarationTVA.MENSUELLE
        d = DeclarationTVA.objects.filter(company=company, debut=debut, fin=fin).first()
        if d is not None and d.statut != DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Déclaration déjà validée : rouvrez-la pour la recalculer."})
        d = d or DeclarationTVA(company=company, debut=debut, fin=fin)
        d.periodicite, d.mode = per, mode
        c = services.calculer(company, debut, fin, mode, per, edits=d.releve_edits)
        self._fill(d, c)
        d.updated_by = request.user
        d.save()
        log_action(request=request, company=company, action="tva.declaration", instance=d,
                   new={"periode": f"{debut}–{fin}", "tva_due": str(d.tva_due), "credit": str(d.credit_reporter)})
        return Response(DeclarationSerializer(d).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _fill(d, c):
        d.tva_collectee = c["collectee"]["total"]
        d.tva_deductible = c["deductible"]["total"]
        d.credit_anterieur = c["credit_anterieur"]
        d.tva_due = c["tva_due"]
        d.credit_reporter = c["credit_reporter"]
        d.donnees = services.jsonable(c)

    def destroy(self, request, pk=None):
        d = self.get_object()
        if d.statut != DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Rouvrez la déclaration avant de la supprimer."})
        d.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def valider(self, request, pk=None):
        d = self.get_object()
        if d.statut != DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Déclaration déjà validée."})
        later = DeclarationTVA.objects.filter(company=d.company, debut__gt=d.fin).exclude(statut=DeclarationTVA.BROUILLON)
        if later.exists():
            raise ValidationError({"detail": "Une déclaration postérieure est déjà validée : rouvrez-la d'abord "
                                             "(le crédit de TVA se reporte d'une période à l'autre)."})
        self._fill(d, services.calculer(d.company, d.debut, d.fin, d.mode, d.periodicite, edits=d.releve_edits))
        d.statut = DeclarationTVA.VALIDEE
        d.updated_by = request.user
        d.save()
        if request.data.get("liquider", True) not in (False, "0", "false") and (d.tva_collectee or d.tva_deductible or d.credit_anterieur):
            services.liquider(d, request.user)
        log_action(request=request, company=d.company, action="tva.validation", instance=d,
                   new={"tva_due": str(d.tva_due), "credit": str(d.credit_reporter)})
        return Response(DeclarationSerializer(d).data)

    @action(detail=True, methods=["post"])
    def liquider(self, request, pk=None):
        d = self.get_object()
        if d.statut == DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Validez d'abord la déclaration."})
        services.liquider(d, request.user)
        return Response(DeclarationSerializer(d).data)

    @action(detail=True, methods=["post"])
    def rouvrir(self, request, pk=None):
        d = self.get_object()
        if d.statut == DeclarationTVA.BROUILLON:
            return Response(DeclarationSerializer(d).data)
        later = DeclarationTVA.objects.filter(company=d.company, debut__gt=d.fin).exclude(statut=DeclarationTVA.BROUILLON)
        if later.exists():
            raise ValidationError({"detail": "Rouvrez d'abord les déclarations des périodes suivantes."})
        if d.ecriture_id:
            if d.ecriture.statut == "validee":
                raise ValidationError({"detail": "L'écriture de liquidation est validée : extournez-la avant de rouvrir."})
            e = d.ecriture
            d.ecriture = None
            d.save(update_fields=["ecriture"])
            e.delete()
        d.statut = DeclarationTVA.BROUILLON
        d.date_depot, d.reference_depot = None, ""
        d.save()
        log_action(request=request, company=d.company, action="tva.reouverture", instance=d)
        return Response(DeclarationSerializer(d).data)

    @action(detail=True, methods=["post"])
    def deposer(self, request, pk=None):
        d = self.get_object()
        if d.statut == DeclarationTVA.BROUILLON:
            raise ValidationError({"detail": "Validez d'abord la déclaration."})
        d.statut = DeclarationTVA.DEPOSEE
        d.date_depot = _date(request.data.get("date_depot") or datetime.date.today().isoformat(), "date_depot")
        d.reference_depot = (request.data.get("reference_depot") or "")[:60]
        d.save()
        log_action(request=request, company=d.company, action="tva.depot", instance=d,
                   new={"date": str(d.date_depot), "reference": d.reference_depot})
        return Response(DeclarationSerializer(d).data)

    @action(detail=True, methods=["get"])
    def exporter(self, request, pk=None):
        d = self.get_object()
        fmt = request.query_params.get("export", "pdf")
        data = d.donnees if d.statut != DeclarationTVA.BROUILLON else services.jsonable(
            services.calculer(d.company, d.debut, d.fin, d.mode, d.periodicite, edits=d.releve_edits))
        if fmt == "edi":
            return _edi(d.company, data, request.query_params.get("forcer") in ("1", "true"),
                        request.query_params.get("controle") in ("1", "true"))
        return exports.envoyer(d.company, data, fmt, statut=d.get_statut_display())


# --------------------------------------------------------------------------- délais de paiement

class DelaisView(CompanyScopedMixin, APIView):
    permission_map = {"*": "tva.consulter", "POST": "tva.saisir"}

    def get(self, request):
        from django.http import HttpResponse
        from . import delais
        company = self.get_company()
        p = request.query_params
        ref = _date(p["date_ref"], "date_ref") if p.get("date_ref") else datetime.date.today()
        rows = delais.factures_fournisseurs(company, ref)
        if p.get("export") == "xlsx":
            sel = [r for r in rows if r["depasse"] and not r["masquee"]]
            resp = HttpResponse(delais.xlsx(company, sel, ref),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resp["Content-Disposition"] = f'attachment; filename="delais_paiement_{ref:%Y%m%d}.xlsx"'
            return resp
        decl = list(DeclarationDelais.objects.filter(company=company).values(
            "id", "annee", "trimestre", "statut", "date_depot", "reference_depot", "nb_factures", "montant"))
        return Response({"date_ref": ref, "delai_legal": delais.DELAI_LEGAL, "resume": delais.resume(rows),
                         "factures": services.jsonable(rows), "declarations": services.jsonable(decl)})

    def post(self, request):
        from . import delais
        company = self.get_company()
        action = request.data.get("action")
        if action == "masquer":
            if delais.masquer(company, request.user, request.data.get("ligne"), request.data.get("motif") or "") is None:
                raise ValidationError({"ligne": "Ligne introuvable."})
        elif action == "afficher":
            delais.afficher(company, request.data.get("ligne"))
        elif action == "declarer":
            if not has_perm(request.user, company, "tva.declarer"):
                raise PermissionDenied("Droit « déclarer » requis.")
            annee, tri = int(request.data.get("annee")), int(request.data.get("trimestre"))
            if tri not in (1, 2, 3, 4):
                raise ValidationError({"trimestre": "Trimestre 1 à 4."})
            fin = datetime.date(annee, tri * 3, 1)
            fin = (fin.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
            rows = [r for r in delais.factures_fournisseurs(company, fin) if r["depasse"] and not r["masquee"]]
            d, _ = DeclarationDelais.objects.get_or_create(company=company, annee=annee, trimestre=tri)
            d.statut = request.data.get("statut") or DeclarationDelais.DEPOSEE
            d.date_depot = _date(request.data["date_depot"], "date_depot") if request.data.get("date_depot") else datetime.date.today()
            d.reference_depot = (request.data.get("reference_depot") or "")[:60]
            d.nb_factures, d.montant = len(rows), sum((r["montant"] for r in rows), Decimal("0"))
            d.save()
            log_action(request=request, company=company, action="delais.declaration", instance=d,
                       new={"periode": f"T{tri} {annee}", "statut": d.statut})
        elif action == "annuler":
            DeclarationDelais.objects.filter(company=company, pk=request.data.get("id")).delete()
        else:
            raise ValidationError({"action": "Action inconnue."})
        return Response({"ok": True})
