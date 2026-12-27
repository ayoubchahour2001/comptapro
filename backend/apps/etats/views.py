import datetime

from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_action
from apps.core.mixins import resolve_company
from apps.core.permissions import has_perm
from apps.fiscal.models import FiscalYear

from . import liasse_rendu, rendu, services


class EtatView(APIView):
    """Paramètres communs : fiscal_year (obligatoire), date_debut, date_fin, validees, format."""

    def setup_params(self, request):
        company = resolve_company(request)
        if not has_perm(request.user, company, "etats.consulter"):
            raise PermissionDenied("Vous n'avez pas accès aux états.")
        p = request.query_params
        fy = FiscalYear.objects.filter(company=company, pk=p.get("fiscal_year")).first()
        if fy is None:
            raise ValidationError({"fiscal_year": "Exercice obligatoire."})

        def d(k):
            if not p.get(k):
                return None
            try:
                return datetime.date.fromisoformat(p[k])
            except ValueError:
                raise ValidationError({k: "Date invalide."})
        dd, df = d("date_debut"), d("date_fin")
        if dd and dd < fy.date_debut:
            dd = fy.date_debut
        if df and df > fy.date_fin:
            df = fy.date_fin
        return company, fy, dd, df, p.get("validees") in ("1", "true"), p.get("export", "json")

    def entete(self, company, fy, dd, df, validees, extra=""):
        lignes = [f"<b>{company.raison_sociale}</b>"
                  + (f" — ICE {company.ice}" if company.ice else "")
                  + (f" — IF {company.identifiant_fiscal}" if company.identifiant_fiscal else ""),
                  f"Exercice {fy.code} : du {fy.date_debut:%d/%m/%Y} au {fy.date_fin:%d/%m/%Y}"
                  f" — Période : du {(dd or fy.date_debut):%d/%m/%Y} au {(df or fy.date_fin):%d/%m/%Y}",
                  ("Écritures validées uniquement" if validees else "Écritures validées et en brouillard")
                  + f" — Montants en {company.devise}"]
        if extra:
            lignes.append(extra)
        return lignes

    def entete_xlsx(self, lines):
        import re
        return [re.sub(r"<[^>]+>", "", l) for l in lines]


class BalanceView(EtatView):
    def get(self, request):
        company, fy, dd, df, validees, fmt = self.setup_params(request)
        p = request.query_params
        aux = p.get("type") == "auxiliaire"
        data = services.balance(company, fiscal_year=fy, date_debut=dd, date_fin=df, auxiliaire=aux,
                                classe=p.get("classe") or None, compte_debut=p.get("compte_debut") or None,
                                compte_fin=p.get("compte_fin") or None, collectif=p.get("collectif") or None,
                                validees=validees, sans_mouvement=p.get("sans_mouvement") in ("1", "true"))
        if fmt == "json":
            return Response(data)
        titre = "Balance auxiliaire" if aux else "Balance générale"
        headers = ["Compte", "Intitulé", "Total débit", "Total crédit", "Solde débiteur", "Solde créditeur"]
        rows, bold = [], []
        current = None
        for l in data["lignes"]:
            if not aux and l["classe"] != current:
                if current is not None:
                    st = next(c for c in data["classes"] if c["classe"] == current)
                    bold.append(len(rows))
                    rows.append([f"Total classe {current}", st["libelle"], st["debit"], st["credit"],
                                 st["solde_debiteur"], st["solde_crediteur"]])
                current = l["classe"]
            rows.append([l["numero"], l["libelle"], l["debit"], l["credit"], l["solde_debiteur"], l["solde_crediteur"]])
        if not aux and current is not None:
            st = next(c for c in data["classes"] if c["classe"] == current)
            bold.append(len(rows))
            rows.append([f"Total classe {current}", st["libelle"], st["debit"], st["credit"],
                         st["solde_debiteur"], st["solde_crediteur"]])
        t = data["totaux"]
        bold.append(len(rows))
        rows.append(["TOTAL GÉNÉRAL", "", t["debit"], t["credit"], t["solde_debiteur"], t["solde_crediteur"]])
        entete = self.entete(company, fy, dd, df, validees)
        nom = f"balance_{'auxiliaire' if aux else 'generale'}_{company.id}_{fy.code}"
        log_action(request=request, company=company, action="etat.export", new={"etat": titre, "format": fmt})
        if fmt == "xlsx":
            wb = rendu.xlsx(titre, self.entete_xlsx(entete), headers, rows, [14, 46, 16, 16, 16, 16], [2, 3, 4, 5], bold)
            return rendu.send_xlsx(wb, f"{nom}.xlsx")
        return rendu.send(rendu.pdf(titre, entete, headers, rows, [22, 76, 23, 23, 23, 23], [2, 3, 4, 5], bold),
                          f"{nom}.pdf")


class GrandLivreView(EtatView):
    def get(self, request):
        company, fy, dd, df, validees, fmt = self.setup_params(request)
        p = request.query_params
        aux = p.get("type") == "auxiliaire"
        data = services.grand_livre(company, fiscal_year=fy, date_debut=dd, date_fin=df, auxiliaire=aux,
                                    compte_debut=p.get("compte_debut") or None, compte_fin=p.get("compte_fin") or None,
                                    classe=p.get("classe") or None, validees=validees)
        if fmt == "json":
            return Response(data)
        headers = ["Date", "Jnl", "Pièce", "Libellé", "Débit", "Crédit", "Solde", "Let."]
        rows, bold, band = [], [], []
        for g in data["comptes"]:
            band.append(len(rows))
            rows.append([g["numero"], "", "", g["libelle"], "", "", "", ""])
            if g["report_debit"] or g["report_credit"]:
                rows.append(["", "", "", "Report", g["report_debit"], g["report_credit"],
                             g["report_debit"] - g["report_credit"], ""])
            for l in g["lignes"]:
                rows.append([l["date"].strftime("%d/%m/%Y"), l["journal"], l["piece"], l["libelle"],
                             l["debit"], l["credit"], l["solde"], l["lettrage"]])
            bold.append(len(rows))
            rows.append(["", "", "", f"Total {g['numero']}", g["total_debit"], g["total_credit"], g["solde_final"], ""])
        entete = self.entete(company, fy, dd, df, validees)
        titre = "Grand livre auxiliaire" if aux else "Grand livre général"
        nom = f"grand_livre_{company.id}_{fy.code}"
        log_action(request=request, company=company, action="etat.export", new={"etat": titre, "format": fmt})
        if fmt == "xlsx":
            wb = rendu.xlsx(titre, self.entete_xlsx(entete), headers, rows, [12, 6, 14, 44, 15, 15, 15, 6], [4, 5, 6], bold)
            return rendu.send_xlsx(wb, f"{nom}.xlsx")
        return rendu.send(rendu.pdf(titre, entete, headers, rows, [18, 10, 22, 70, 22, 22, 22, 9], [4, 5, 6], bold, band),
                          f"{nom}.pdf")


class BilanView(EtatView):
    def get(self, request):
        company, fy, _, df, validees, fmt = self.setup_params(request)
        data = services.bilan(company, fy, df, validees)
        prev = services.previous_year(fy)
        data["exercice_precedent"] = None
        if prev is not None:
            pdata = services.bilan(company, prev, None, validees)
            data["exercice_precedent"] = prev.code
            for g, pg in zip(data["actif"], pdata["actif"]):
                for l, pl in zip(g["lignes"], pg["lignes"]):
                    l["net_n1"] = pl["net"]
                g["total"]["net_n1"] = pg["total"]["net"]
            for g, pg in zip(data["passif"], pdata["passif"]):
                for l, pl in zip(g["lignes"], pg["lignes"]):
                    l["montant_n1"] = pl["montant"]
                g["total_n1"] = pg["total"]
            data["total_actif"]["net_n1"] = pdata["total_actif"]["net"]
            data["total_passif_n1"] = pdata["total_passif"]
        if fmt == "json":
            return Response(data)
        arrete = df or fy.date_fin
        entete = self.entete(company, fy, None, arrete, validees, f"Bilan arrêté au {arrete:%d/%m/%Y}")
        n1 = data["exercice_precedent"]
        rows, bold, band = [], [], []
        band.append(len(rows))
        rows.append(["ACTIF", "", "Brut", "Amort. et prov.", f"Net {fy.code}", f"Net {n1}" if n1 else ""])
        for g in data["actif"]:
            bold.append(len(rows))
            rows.append([g["titre"], "", "", "", "", ""])
            for l in g["lignes"]:
                rows.append([l["code"], l["libelle"], l["brut"], l["amort"], l["net"], l.get("net_n1", "")])
            bold.append(len(rows))
            rows.append(["", "Total " + g["titre"].lower(), g["total"]["brut"], g["total"]["amort"], g["total"]["net"],
                         g["total"].get("net_n1", "")])
        ta = data["total_actif"]
        band.append(len(rows))
        rows.append(["", "TOTAL ACTIF", ta["brut"], ta["amort"], ta["net"], ta.get("net_n1", "")])
        rows.append(["", "", "", "", "", ""])
        band.append(len(rows))
        rows.append(["PASSIF", "", "", "", f"Exercice {fy.code}", f"Exercice {n1}" if n1 else ""])
        for g in data["passif"]:
            bold.append(len(rows))
            rows.append([g["titre"], "", "", "", "", ""])
            for l in g["lignes"]:
                rows.append([l["code"], l["libelle"], "", "", l["montant"], l.get("montant_n1", "")])
            bold.append(len(rows))
            rows.append(["", "Total " + g["titre"].lower(), "", "", g["total"], g.get("total_n1", "")])
        band.append(len(rows))
        rows.append(["", "TOTAL PASSIF", "", "", data["total_passif"], data.get("total_passif_n1", "")])
        headers = ["Réf.", "Poste", "", "", "", ""]
        nom = f"bilan_{company.id}_{fy.code}"
        log_action(request=request, company=company, action="etat.export", new={"etat": "Bilan", "format": fmt})
        if fmt == "xlsx":
            wb = rendu.xlsx("Bilan", self.entete_xlsx(entete), headers, rows, [8, 52, 16, 16, 16, 16], [2, 3, 4, 5], bold)
            return rendu.send_xlsx(wb, f"{nom}.xlsx")
        return rendu.send(rendu.pdf("Bilan", entete, headers, rows, [12, 78, 24, 24, 24, 24], [2, 3, 4, 5], bold, band),
                          f"{nom}.pdf")


class CpcView(EtatView):
    def get(self, request):
        company, fy, _, df, validees, fmt = self.setup_params(request)
        data = services.cpc(company, fy, df, validees)
        prev = services.previous_year(fy)
        data["exercice_precedent"] = prev.code if prev else None
        if prev is not None:
            pdata = services.cpc(company, prev, None, validees)
            for s, ps in zip(data["sections"], pdata["sections"]):
                for l, pl in zip(s["lignes"], ps["lignes"]):
                    l["montant_n1"] = pl["montant"]
                s["total_n1"] = ps["total"]
            for r, pr in zip(data["resultats"], pdata["resultats"]):
                r["montant_n1"] = pr["montant"]
        if fmt == "json":
            return Response(data)
        arrete = df or fy.date_fin
        entete = self.entete(company, fy, None, arrete, validees, f"Compte de produits et charges au {arrete:%d/%m/%Y}")
        n1 = data["exercice_precedent"]
        rows, bold, band = [], [], []
        res_after = {}
        for r in data["resultats"]:
            res_after.setdefault(r["apres"], []).append(r)
        for s in data["sections"]:
            bold.append(len(rows))
            rows.append([s["code"], s["libelle"], "", ""])
            for l in s["lignes"]:
                rows.append(["", l["libelle"], l["montant"], l.get("montant_n1", "")])
            bold.append(len(rows))
            rows.append(["", f"Total {s['code']}", s["total"], s.get("total_n1", "")])
            for r in res_after.get(s["code"], []):
                band.append(len(rows))
                rows.append([r["code"], r["libelle"], fmt_signed(r["montant"]), fmt_signed(r.get("montant_n1"))])
        headers = ["Réf.", "Désignation", f"Exercice {fy.code}", f"Exercice {n1}" if n1 else ""]
        nom = f"cpc_{company.id}_{fy.code}"
        log_action(request=request, company=company, action="etat.export", new={"etat": "CPC", "format": fmt})
        if fmt == "xlsx":
            wb = rendu.xlsx("CPC", self.entete_xlsx(entete), headers,
                            [[v if not isinstance(v, str) or v == "" else v for v in r] for r in rows],
                            [8, 64, 18, 18], [2, 3], bold)
            return rendu.send_xlsx(wb, f"{nom}.xlsx")
        return rendu.send(rendu.pdf("Compte de produits et charges (CPC)", entete, headers, rows,
                                    [14, 116, 28, 28], [2, 3], bold, band), f"{nom}.pdf")


def fmt_signed(v):
    if v is None or v == "":
        return ""
    return ("-" if v < 0 else "") + rendu.fmt0(abs(v))


class IndicateursView(EtatView):
    def get(self, request):
        company, fy, dd, df, _, _ = self.setup_params(request)
        return Response(services.indicateurs(company, fy, dd, df))


# ---------------------------------------------------------------- Liasse fiscale

from rest_framework import serializers as drf_serializers  # noqa: E402

from . import liasse as liasse_mod  # noqa: E402
from .models import LiasseSaisie  # noqa: E402


class LiasseView(EtatView):
    """GET : tous les tableaux (JSON) ou export=xlsx|pdf ; tableau=T10 pour un seul tableau."""

    def get(self, request):
        company, fy, _, _, _, fmt = self.setup_params(request)
        codes = [c for c in (request.query_params.get("tableau") or "").split(",") if c] or None
        tables = liasse_mod.liasse(company, fy, codes)
        if fmt == "json":
            return Response({"tableaux": tables, "exercice": fy.code,
                             "exercice_precedent": liasse_mod.services.previous_year(fy).code
                             if liasse_mod.services.previous_year(fy) else None})
        suffix = f"_{codes[0]}" if codes and len(codes) == 1 else ""
        nom = f"liasse_{company.id}_{fy.code}{suffix}"
        log_action(request=request, company=company, action="etat.export",
                   new={"etat": "Liasse fiscale", "tableaux": codes or "tous", "export": fmt})
        if fmt == "xlsx":
            return rendu.send_xlsx(liasse_rendu.liasse_xlsx(company, fy, tables, liasse_mod.lignes_rendues), f"{nom}.xlsx")
        return rendu.send(liasse_rendu.liasse_pdf(company, fy, tables, liasse_mod.lignes_rendues), f"{nom}.pdf")


class LiasseSaisieInput(drf_serializers.Serializer):
    fiscal_year = drf_serializers.IntegerField()
    code = drf_serializers.ChoiceField(choices=sorted(liasse_mod.MANUAL_CODES))
    data = drf_serializers.DictField(child=drf_serializers.ListField(child=drf_serializers.ListField(
        child=drf_serializers.CharField(allow_blank=True, max_length=500), max_length=20), max_length=300))


class LiasseSaisieView(APIView):
    def put(self, request):
        company = resolve_company(request)
        if not has_perm(request.user, company, "liasse.saisir"):
            raise PermissionDenied("Vous n'avez pas le droit de compléter la liasse.")
        s = LiasseSaisieInput(data=request.data)
        s.is_valid(raise_exception=True)
        fy = FiscalYear.objects.filter(company=company, pk=s.validated_data["fiscal_year"]).first()
        if fy is None:
            raise ValidationError({"fiscal_year": "Exercice invalide."})
        obj, _ = LiasseSaisie.objects.get_or_create(company=company, fiscal_year=fy, code=s.validated_data["code"])
        old = obj.data
        obj.data = s.validated_data["data"]
        obj.updated_by = request.user
        obj.save()
        log_action(request=request, company=company, action="liasse.saisie", instance=fy,
                   object_repr=f"Liasse {fy.code} — tableau {obj.code}", old=old or None, new=obj.data)
        t = liasse_mod.liasse(company, fy, [obj.code])[0]
        return Response(t)
