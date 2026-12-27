"""
Délais de paiement (loi n° 69-21) : factures fournisseurs non rapprochées de leur paiement,
délai légal de 60 jours à compter de la date de facture (sauf accord, à traiter par la comptable).
"""
import datetime
import io
from decimal import Decimal

from django.db.models import Q
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from apps.ledger.models import Ecriture, LigneEcriture

from .models import DelaiExclusion

DELAI_LEGAL = 60
ZERO = Decimal("0.00")


def factures_fournisseurs(company, date_ref=None, seuil=DELAI_LEGAL):
    """Factures d'achat non rapprochées (ligne fournisseur au crédit, non lettrée), avec leur retard."""
    date_ref = date_ref or datetime.date.today()
    qs = (LigneEcriture.objects.filter(company=company, credit__gt=0, lettrage="", ecriture__date__lte=date_ref)
          .filter(Q(compte__numero__startswith="441") | Q(compte_auxiliaire__compte_collectif__numero__startswith="441"))
          .exclude(ecriture__source=Ecriture.ANOUVEAUX)
          .exclude(ecriture__facture__date_paiement__isnull=False)
          .filter(Q(ecriture__journal__type_journal="achat") | Q(ecriture__facture__isnull=False))
          .select_related("ecriture", "ecriture__journal", "ecriture__facture", "compte", "compte_auxiliaire",
                          "delai_exclusion")
          .order_by("ecriture__date", "id"))
    out = []
    for l in qs:
        e = l.ecriture
        f = getattr(e, "facture", None)
        t = l.compte_auxiliaire or l.compte
        dfac = f.date if f else e.date
        legal = dfac + datetime.timedelta(days=seuil)
        convenue = (f.echeance if f else None) or l.echeance
        retard = (date_ref - legal).days
        ex = getattr(l, "delai_exclusion", None)
        out.append({
            "ligne_id": l.id, "ecriture_id": e.id, "facture_id": f.id if f else None, "journal": e.journal.code,
            "piece": e.numero_piece, "numero_facture": f.numero if f else (e.reference or e.numero_piece),
            "date_facture": dfac, "echeance_legale": legal, "echeance_convenue": convenue,
            "jours_retard": max(retard, 0), "depasse": retard > 0,
            "fournisseur": t.libelle, "fournisseur_numero": t.numero, "if": t.identifiant_fiscal, "ice": t.ice,
            "designation": (f.libelle if f and f.libelle else e.libelle), "montant": l.credit,
            "masquee": ex is not None, "motif": ex.motif if ex else "",
        })
    return out


def resume(rows):
    dep = [r for r in rows if r["depasse"] and not r["masquee"]]
    return {"non_rapprochees": len(rows), "depassees": len(dep), "montant_depasse": sum((r["montant"] for r in dep), ZERO),
            "masquees": sum(1 for r in rows if r["masquee"])}


def masquer(company, user, ligne_id, motif=""):
    l = LigneEcriture.objects.filter(company=company, pk=ligne_id).first()
    if l is None:
        return None
    ex, _ = DelaiExclusion.objects.update_or_create(company=company, ligne=l,
                                                    defaults={"motif": motif[:200], "created_by": user})
    return ex


def afficher(company, ligne_id):
    DelaiExclusion.objects.filter(company=company, ligne_id=ligne_id).delete()


def xlsx(company, rows, date_ref):
    wb = Workbook()
    ws = wb.active
    ws.title = "DELAIS DE PAIEMENT"
    thin = Side(style="thin", color="000000")
    ws["A1"] = "DÉCLARATION DES DÉLAIS DE PAIEMENT — factures fournisseurs non réglées dans le délai légal"
    ws["A1"].font = Font(name="Times New Roman", bold=True, size=13, underline="single")
    ws["A2"] = (f"{company.raison_sociale} — IF {company.identifiant_fiscal or '—'} — ICE {company.ice or '—'} — "
                f"situation au {date_ref:%d/%m/%Y} — délai légal {DELAI_LEGAL} jours")
    ws["A2"].font = Font(name="Times New Roman", italic=True)
    head = ["Fournisseur", "IF", "ICE", "N° facture", "Date facture", "Désignation", "Échéance légale (60 j)",
            "Échéance convenue", "Jours de retard", "Mois de retard", "Montant TTC non payé", "N° pièce"]
    for c, h in enumerate(head, start=1):
        cell = ws.cell(row=4, column=c, value=h)
        cell.font = Font(name="Times New Roman", bold=True)
        cell.fill = PatternFill("solid", fgColor="E6E6E6")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    r = 5
    total = ZERO
    for x in rows:
        vals = [x["fournisseur"], x["if"], x["ice"], x["numero_facture"], x["date_facture"], x["designation"],
                x["echeance_legale"], x["echeance_convenue"], x["jours_retard"], -(-x["jours_retard"] // 30),
                float(x["montant"]), x["piece"]]
        for c, v in enumerate(vals, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font = Font(name="Times New Roman")
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if isinstance(v, datetime.date):
                cell.number_format = "DD/MM/YYYY"
            if c == 11:
                cell.number_format = "#,##0.00"
            if c in (2, 3):
                cell.number_format = "@"
        total += x["montant"]
        r += 1
    ws.cell(row=r, column=10, value="TOTAL").font = Font(name="Times New Roman", bold=True)
    c = ws.cell(row=r, column=11, value=float(total))
    c.font, c.number_format = Font(name="Times New Roman", bold=True), "#,##0.00"
    for col, w in zip("ABCDEFGHIJKL", (30, 12, 18, 14, 12, 34, 14, 14, 10, 10, 16, 12)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
