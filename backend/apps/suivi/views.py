"""
Suivi du dossier : où en est la comptabilité de la société, mois par mois.
  1) déclarations fiscales et sociales (TVA, délais de paiement, IR, CNSS, IS…) ;
  2) écritures comptables par journal (dernier mois saisi) ;
  3) lettrage des comptes clients, fournisseurs et sous-comptes (dernier mois rapproché).
"""
import datetime

from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.mixins import CompanyScopedMixin
from apps.fiscal.models import FiscalYear
from apps.ledger.models import Ecriture, Journal, LigneEcriture
from apps.tva.models import DeclarationDelais, DeclarationTVA

from .models import SuiviDeclaration

MANUELLES = [("ir", "IR sur salaires (état 9421 / versement)", "mensuelle"),
             ("cnss", "CNSS (bordereau de déclaration des salaires)", "mensuelle"),
             ("is", "Acomptes d'IS", "trimestrielle")]
MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def _mois_exercice(fy):
    out, d = [], fy.date_debut.replace(day=1)
    while d <= fy.date_fin and len(out) < 24:
        out.append(d)
        d = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return out


def _fin_mois(d):
    return (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)


def _ligne(code, libelle, mois, statuts, extra=None):
    """statuts : {mois: 'fait'|'brouillon'|'a_faire'|'na'|'futur'} → dernier mois « fait » et retard."""
    cells = [{"mois": m.isoformat(), "statut": statuts.get(m, "na")} for m in mois]
    faits = [m for m in mois if statuts.get(m) == "fait"]
    dernier = faits[-1] if faits else None
    retard = any(statuts.get(m) == "a_faire" for m in mois)
    return {"code": code, "libelle": libelle, "cellules": cells, "dernier": dernier.isoformat() if dernier else None,
            "a_jour": not retard, **(extra or {})}


class SuiviView(CompanyScopedMixin, APIView):
    permission_map = {"*": "ecriture.consulter", "POST": "suivi.gerer"}

    def get(self, request):
        company = self.get_company()
        fy = FiscalYear.objects.filter(company=company, pk=request.query_params.get("fiscal_year")).first()
        if fy is None:
            raise ValidationError({"fiscal_year": "Exercice invalide."})
        today = datetime.date.today()
        mois = _mois_exercice(fy)
        echu = {m: _fin_mois(m) < today for m in mois}           # période terminée
        # échéance de dépôt : fin du mois suivant la période (TVA, IR, CNSS…)
        exigible = {m: (_fin_mois(m) + datetime.timedelta(days=31)) < today for m in mois}

        def base(periodicite):
            out = {}
            for m in mois:
                if periodicite == "trimestrielle" and m.month % 3 != 0:
                    out[m] = "na"
                else:
                    out[m] = "a_faire" if exigible[m] else ("en_cours" if echu[m] else "futur")
            return out

        # ---- 1. déclarations
        decl = []
        per_tva = "trimestrielle" if company.regime_tva == "trimestrielle" else "mensuelle"
        st = base(per_tva)
        for d in DeclarationTVA.objects.filter(company=company, fin__gte=fy.date_debut, debut__lte=fy.date_fin):
            m = d.fin.replace(day=1)
            if m in st:
                st[m] = "fait" if d.statut != DeclarationTVA.BROUILLON else "brouillon"
        decl.append(_ligne("tva", f"Déclaration de TVA ({per_tva})", mois, st, {"lien": "/tva/declaration"}))
        st = base("trimestrielle")
        for d in DeclarationDelais.objects.filter(company=company):
            m = datetime.date(d.annee, d.trimestre * 3, 1)
            if m in st:
                st[m] = "fait"
        decl.append(_ligne("delais", "Délais de paiement (trimestrielle)", mois, st, {"lien": "/tva/delais"}))
        manu = {(s.code, s.mois): s for s in SuiviDeclaration.objects.filter(company=company, mois__in=mois)}
        for code, lib, per in MANUELLES:
            st = base(per)
            for m in mois:
                s = manu.get((code, m))
                if s is not None and st[m] != "na":
                    st[m] = "fait" if s.fait else st[m]
            decl.append(_ligne(code, lib, mois, st, {"manuel": True}))

        # ---- 2. écritures par journal
        counts = {}
        for r in (Ecriture.objects.filter(company=company, date__range=(fy.date_debut, fy.date_fin))
                  .exclude(source=Ecriture.ANOUVEAUX).annotate(m=TruncMonth("date"))
                  .values("journal_id", "m").annotate(n=Count("id"), b=Count("id", filter=Q(statut=Ecriture.BROUILLARD)))):
            counts[(r["journal_id"], r["m"])] = (r["n"], r["b"])
        journaux = []
        for j in Journal.objects.filter(company=company, est_actif=True).order_by("code"):
            cells, dernier = [], None
            for m in mois:
                n, b = counts.get((j.id, m), (0, 0))
                if n:
                    dernier = m
                cells.append({"mois": m.isoformat(), "nb": n, "brouillards": b,
                              "statut": "fait" if n else ("a_faire" if echu[m] else "futur")})
            attendu = max([m for m in mois if echu[m]], default=None)
            journaux.append({"code": j.code, "libelle": j.libelle, "type": j.type_journal, "cellules": cells,
                             "dernier": dernier.isoformat() if dernier else None,
                             "a_jour": dernier is not None and attendu is not None and dernier >= attendu})

        # ---- 3. lettrage des comptes de tiers (clients 342, fournisseurs 441 et leurs sous-comptes)
        rows = (LigneEcriture.objects.filter(company=company, ecriture__date__range=(fy.date_debut, fy.date_fin))
                .exclude(ecriture__source=Ecriture.ANOUVEAUX)
                .filter(Q(compte__numero__startswith="342") | Q(compte__numero__startswith="441"))
                .annotate(m=TruncMonth("ecriture__date"))
                .values("compte_id", "compte__numero", "compte__libelle", "compte_auxiliaire_id",
                        "compte_auxiliaire__numero", "compte_auxiliaire__libelle", "m")
                .annotate(n=Count("id"), l=Count("id", filter=~Q(lettrage=""))))
        comptes = {}
        for r in rows:
            k = r["compte_auxiliaire_id"] or r["compte_id"]
            c = comptes.setdefault(k, {"numero": r["compte_auxiliaire__numero"] or r["compte__numero"],
                                       "libelle": r["compte_auxiliaire__libelle"] or r["compte__libelle"],
                                       "type": "client" if r["compte__numero"].startswith("342") else "fournisseur",
                                       "mois": {}})
            n, l = c["mois"].get(r["m"], (0, 0))
            c["mois"][r["m"]] = (n + r["n"], l + r["l"])
        lettrage = []
        for k, c in sorted(comptes.items(), key=lambda kv: (kv[1]["type"], kv[1]["numero"])):
            cells, dernier, stop = [], None, False
            for m in mois:
                n, l = c["mois"].get(m, (0, 0))
                s = "vide" if n == 0 else ("fait" if l == n else ("partiel" if l else "a_faire"))
                cells.append({"mois": m.isoformat(), "nb": n, "lettrees": l, "statut": s})
                if s in ("partiel", "a_faire"):
                    stop = True
                elif s == "fait" and not stop:
                    dernier = m
            lettrage.append({"id": k, "numero": c["numero"], "libelle": c["libelle"], "type": c["type"], "cellules": cells,
                             "dernier": dernier.isoformat() if dernier else None, "a_jour": not stop})
        return Response({"exercice": fy.code, "aujourdhui": today, "mois": [m.isoformat() for m in mois],
                         "mois_labels": [f"{MOIS_COURTS[m.month - 1]}" for m in mois],
                         "declarations": decl, "journaux": journaux, "lettrage": lettrage})

    def post(self, request):
        company = self.get_company()
        code = request.data.get("code")
        if code not in {c for c, _, _ in MANUELLES}:
            raise ValidationError({"code": "Seules les déclarations IR, CNSS et IS se cochent à la main."})
        try:
            m = datetime.date.fromisoformat(str(request.data.get("mois"))[:10]).replace(day=1)
        except ValueError:
            raise ValidationError({"mois": "Mois invalide."})
        fait = request.data.get("fait", True) not in (False, "0", "false")
        if fait:
            SuiviDeclaration.objects.update_or_create(company=company, code=code, mois=m, defaults={
                "fait": True, "date": datetime.date.today(), "updated_by": request.user})
        else:
            SuiviDeclaration.objects.filter(company=company, code=code, mois=m).delete()
        return Response({"ok": True})
