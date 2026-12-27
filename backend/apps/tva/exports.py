"""Édition de la déclaration de TVA et du relevé des déductions (PDF et Excel)."""
import datetime
import io
from decimal import Decimal

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.etats.rendu import send, send_xlsx

from .services import jsonable

BLACK = colors.black
HEAD = colors.HexColor("#E6E6E6")
TOT = colors.HexColor("#DCDCDC")


def D(v):
    if v in (None, ""):
        return Decimal("0")
    return Decimal(str(v))


def fmt(v):
    v = D(v)
    if v == 0:
        return "0,00"
    return ("-" if v < 0 else "") + f"{abs(v):,.2f}".replace(",", " ").replace(".", ",")


def dfr(v):
    if not v:
        return ""
    try:
        return datetime.date.fromisoformat(str(v)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(v)


def _periode(d):
    return f"du {dfr(d['debut'])} au {dfr(d['fin'])}"


def _mode(d):
    return "encaissements / paiements" if d["mode"] == "encaissements" else "débits (date de facture)"


def _taux(v):
    return f"{D(v):g} %".replace(".", ",")


def _lignes_recap(d):
    rows = [("A", "TVA FACTURÉE (chiffre d'affaires imposable)", "", "", "s")]
    for t in d["collectee"]["par_taux"]:
        rows.append(("", f"Opérations imposables au taux de {_taux(t['taux'])}", t["base_ht"], t["tva"], ""))
    rows.append(("", "Total TVA facturée", d["collectee"]["total_ht"], d["collectee"]["total"], "t"))
    rows.append(("B", "TVA RÉCUPÉRABLE (déductions)", "", "", "s"))
    rows.append(("", "Sur achats et charges (non immobilisables)", d["deductible"]["charges"]["base_ht"],
                 d["deductible"]["charges"]["tva"], ""))
    rows.append(("", "Sur immobilisations", d["deductible"]["immobilisations"]["base_ht"],
                 d["deductible"]["immobilisations"]["tva"], ""))
    rows.append(("", f"Crédit de TVA antérieur ({d.get('credit_anterieur_source', '')})", "", d["credit_anterieur"], ""))
    rows.append(("", "Total TVA récupérable + crédit", "",
                 D(d["deductible"]["total"]) + D(d["credit_anterieur"]), "t"))
    rows.append(("C", "TVA DUE (A − B)", "", d["tva_due"], "T"))
    rows.append(("D", "CRÉDIT DE TVA À REPORTER (B − A)", "", d["credit_reporter"], "T"))
    return rows


def envoyer(company, data, fmt_, statut=""):
    d = jsonable(data)
    nom = f"TVA_{company.raison_sociale}_{d['debut'][:7]}".replace(" ", "_")
    if fmt_ == "xlsx":
        return send_xlsx(_xlsx(company, d, statut), f"{nom}.xlsx")
    return send(_pdf(company, d, statut), f"{nom}.pdf")


# --------------------------------------------------------------------------- PDF

def _pdf(company, d, statut):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=f"Déclaration de TVA {company.raison_sociale}")
    st_t = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=14, leading=17, alignment=1)
    st_c = ParagraphStyle("c", fontName="Helvetica", fontSize=8, leading=10)
    st_s = ParagraphStyle("s", fontName="Helvetica", fontSize=6.4, leading=7.6)
    st_cb = ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=8, leading=10)
    st_n = ParagraphStyle("n", fontName="Helvetica-Oblique", fontSize=7, leading=9)
    W = A4[0] - 24 * mm
    story = [Paragraph("DÉCLARATION DE LA TAXE SUR LA VALEUR AJOUTÉE", st_t), Spacer(1, 2 * mm)]
    ident = Table([
        [Paragraph(f"Raison sociale : <b>{company.raison_sociale}</b>", st_c), Paragraph(f"Période : <b>{_periode(d)}</b>", st_c)],
        [Paragraph(f"Identifiant fiscal : <b>{company.identifiant_fiscal or '—'}</b> &nbsp; ICE : <b>{company.ice or '—'}</b>", st_c),
         Paragraph(f"Régime : <b>{_mode(d)}</b>", st_c)],
        [Paragraph(f"Adresse : {' '.join(filter(None, [company.adresse, company.ville])) or '—'}", st_c),
         Paragraph(f"Statut : <b>{statut}</b> — montants en dirhams", st_c)],
    ], colWidths=[W * 0.58, W * 0.42])
    ident.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, BLACK), ("LINEAFTER", (0, 0), (0, -1), 0.4, BLACK)]))
    story += [ident, Spacer(1, 4 * mm)]
    data = [["", "Désignation", "Base hors taxe", "TVA"]]
    sty = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("GRID", (0, 0), (-1, -1), 0.4, BLACK),
           ("BOX", (0, 0), (-1, -1), 1.2, BLACK), ("BACKGROUND", (0, 0), (-1, 0), HEAD),
           ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
           ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for r, (code, lab, base, tva, s) in enumerate(_lignes_recap(d), start=1):
        data.append([code, Paragraph(lab, st_cb if s else st_c), fmt(base) if base != "" else "", fmt(tva) if tva != "" else ""])
        if s == "s":
            sty.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F2F2F2")))
        elif s in ("t", "T"):
            sty.append(("FONT", (0, r), (-1, r), "Helvetica-Bold", 8.5 if s == "T" else 8))
            if s == "T":
                sty.append(("BACKGROUND", (0, r), (-1, r), TOT))
    t = Table(data, colWidths=[8 * mm, W - 78 * mm, 35 * mm, 35 * mm])
    t.setStyle(TableStyle(sty))
    story += [t, Spacer(1, 2 * mm)]
    for a in d.get("avertissements", []):
        story.append(Paragraph("• " + a, st_n))
    # relevé des déductions
    rel = d["deductible"]["releve"]
    story += [PageBreak(), Paragraph("RELEVÉ DES DÉDUCTIONS", st_t),
              Paragraph(f"{company.raison_sociale} — période {_periode(d)}", ParagraphStyle("x", parent=st_c, alignment=1)),
              Spacer(1, 3 * mm)]
    head = ["N° pièce", "N° facture", "Fournisseur", "ICE", "IF", "Désignation", "HT", "Taux", "TVA", "TTC", "Mois",
            "Rég.", "Pror."]
    rows = [head]
    for r in rel:
        rows.append([r.get("piece", ""), r["numero_facture"], Paragraph(r["fournisseur"] or "", st_s), r["ice"] or "",
                     r["if"] or "", Paragraph((r["designation"] or "")[:60], st_s), fmt(r["base_ht"]), _taux(r["taux"]),
                     fmt(r["tva"]), fmt(r["ttc"]), r.get("mois", ""), r.get("regime", ""), r.get("prorata", "100")])
    tot_ht = sum((D(r["base_ht"]) for r in rel), Decimal(0))
    tot_tva = sum((D(r["tva"]) for r in rel), Decimal(0))
    rows.append(["", "", "TOTAL", "", "", "", fmt(tot_ht), "", fmt(tot_tva), fmt(tot_ht + tot_tva), "", "", ""])
    widths = [15, 17, 30, 23, 13, 34, 18, 10, 16, 18, 14, 7, 8]
    scale = (W / mm) / sum(widths)
    rt = Table(rows, colWidths=[w * scale * mm for w in widths], repeatRows=1)
    rt.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 6.4), ("GRID", (0, 0), (-1, -1), 0.3, BLACK),
                            ("BOX", (0, 0), (-1, -1), 1.1, BLACK), ("BACKGROUND", (0, 0), (-1, 0), HEAD),
                            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.4), ("ALIGN", (6, 1), (9, -1), "RIGHT"),
                            ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 6.4), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("BACKGROUND", (0, -1), (-1, -1), TOT),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(rt if rel else Paragraph("Aucune TVA déductible sur la période.", st_c))
    story += [Spacer(1, 3 * mm), Paragraph("Document de travail généré par ComptaPro — à vérifier avant dépôt sur SIMPL-TVA "
                                           "(prorata, retenues à la source et régimes particuliers non traités).", st_n)]
    doc.build(story)
    return HttpResponse(buf.getvalue(), content_type="application/pdf")


# --------------------------------------------------------------------------- Excel

THIN = Side(style="thin", color="000000")
MED = Side(style="medium", color="000000")
FILL_H = PatternFill("solid", fgColor="E6E6E6")
FILL_T = PatternFill("solid", fgColor="DCDCDC")
NUM = '#,##0.00'


def _cells(ws, r, values, bold=False, fill=None, nums=()):
    for c, v in enumerate(values, start=1):
        cell = ws.cell(row=r, column=c)
        if c in nums and v not in ("", None):
            cell.value = float(D(v))
            cell.number_format = NUM
        else:
            cell.value = v if v != "" else None
        cell.font = Font(name="Times New Roman", bold=bold, size=10)
        cell.border = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
        if fill:
            cell.fill = fill


def _xlsx(company, d, statut):
    wb = Workbook()
    ws = wb.active
    ws.title = "DECLARATION"
    ws["A1"] = "DÉCLARATION DE LA TAXE SUR LA VALEUR AJOUTÉE"
    ws["A1"].font = Font(name="Times New Roman", bold=True, size=13, underline="single")
    ws["A2"] = f"{company.raison_sociale} — IF {company.identifiant_fiscal or '—'} — ICE {company.ice or '—'}"
    ws["A3"] = f"Période {_periode(d)} — régime : {_mode(d)} — statut : {statut} — montants en dirhams"
    for c in ("A2", "A3"):
        ws[c].font = Font(name="Times New Roman", italic=True)
    _cells(ws, 5, ["", "Désignation", "Base hors taxe", "TVA"], bold=True, fill=FILL_H)
    r = 6
    for code, lab, base, tva, s in _lignes_recap(d):
        _cells(ws, r, [code, lab, base, tva], bold=bool(s), fill=FILL_T if s == "T" else None, nums=(3, 4))
        r += 1
    for a in d.get("avertissements", []):
        r += 1
        ws.cell(row=r, column=2, value="• " + a).font = Font(name="Times New Roman", italic=True, size=9)
    for c, w in zip("ABCD", (5, 62, 18, 18)):
        ws.column_dimensions[c].width = w

    rel = wb.create_sheet("RELEVE DEDUCTIONS")
    rel["A1"] = "RELEVÉ DES DÉDUCTIONS"
    rel["A1"].font = Font(name="Times New Roman", bold=True, size=13, underline="single")
    rel["A2"] = f"{company.raison_sociale} — période {_periode(d)}"
    head = ["N° pièce", "N° facture", "Fournisseur", "ICE", "IF", "Désignation", "Montant HT", "Taux TVA",
            "Montant TVA", "Montant TTC", "Mois", "Régime", "Prorata", "Date facture", "Date paiement", "Mode paiement"]
    _cells(rel, 4, head, bold=True, fill=FILL_H)
    r = 5
    for x in d["deductible"]["releve"]:
        _cells(rel, r, [x.get("piece", ""), x["numero_facture"], x["fournisseur"], x["ice"], x["if"], x["designation"],
                        x["base_ht"], f"{D(x['taux']):g}", x["tva"], x["ttc"], x.get("mois", ""), x.get("regime", ""),
                        x.get("prorata", "100"), dfr(x["date_facture"]), dfr(x["date_paiement"]),
                        x.get("mode_paiement", "")], nums=(7, 9, 10))
        for c in (4, 5):  # ICE / IF en texte (zéros de tête)
            rel.cell(row=r, column=c).number_format = "@"
        r += 1
    rows = d["deductible"]["releve"]
    _cells(rel, r, ["", "", "TOTAL", "", "", "", sum((D(x["base_ht"]) for x in rows), Decimal(0)), "",
                    sum((D(x["tva"]) for x in rows), Decimal(0)), sum((D(x["ttc"]) for x in rows), Decimal(0)),
                    "", "", "", "", "", ""], bold=True, fill=FILL_T, nums=(7, 9, 10))
    for c, w in zip("ABCDEFGHIJKLMNOP", (12, 14, 30, 18, 12, 34, 14, 9, 13, 14, 11, 8, 8, 12, 13, 14)):
        rel.column_dimensions[c].width = w
    rel.freeze_panes = "A5"

    col = wb.create_sheet("TVA FACTUREE")
    _cells(col, 1, ["Date", "Journal", "Pièce", "Client", "ICE", "Libellé", "Base HT", "Taux", "TVA", "Date encaissement"],
           bold=True, fill=FILL_H)
    for k, o in enumerate(d["collectee"]["operations"], start=2):
        _cells(col, k, [dfr(o["date"]), o["journal"], o["piece"], o["tiers"], o["ice"], o["libelle"], o["base_ht"],
                        f"{D(o['taux']):g}", o["tva"], dfr(o["date_paiement"])], nums=(7, 9))
    for c, w in zip("ABCDEFGHIJ", (12, 8, 14, 30, 18, 36, 14, 7, 13, 16)):
        col.column_dimensions[c].width = w
    for s in wb.worksheets:
        s.page_setup.paperSize = s.PAPERSIZE_A4
        s.page_setup.fitToWidth, s.page_setup.fitToHeight = 1, 0
        s.sheet_properties.pageSetUpPr.fitToPage = True
    rel.page_setup.orientation = col.page_setup.orientation = "landscape"
    return wb


# --------------------------------------------------------------------------- EDI SIMPL-TVA (relevé des déductions)

def controles_edi(company, d):
    """Contrôles avant génération du fichier : ce qui ferait refuser le dépôt sur SIMPL-TVA."""
    erreurs, avert = [], []
    if not (company.identifiant_fiscal or "").strip().isdigit():
        erreurs.append("Identifiant fiscal (IF) de la société manquant ou invalide : renseignez-le dans la fiche société.")
    for i, r in enumerate(d["deductible"]["releve"], start=1):
        p = f"Ligne {i} ({r['numero_facture']}) : "
        if not str(r.get("if") or "").strip():
            avert.append(p + f"IF du fournisseur {r['fournisseur'] or '?'} manquant.")
        ice = str(r.get("ice") or "").strip()
        if not (ice.isdigit() and len(ice) == 15):
            avert.append(p + f"ICE du fournisseur {r['fournisseur'] or '?'} manquant ou différent de 15 chiffres.")
        if not r.get("date_paiement"):
            avert.append(p + "date de paiement manquante (facture non rapprochée).")
        if not r.get("mode_code"):
            avert.append(p + "mode de paiement manquant.")
    return erreurs, avert


def _periode_edi(d):
    debut = datetime.date.fromisoformat(str(d["debut"])[:10])
    if d.get("periodicite") == "trimestrielle":
        return debut.year, (debut.month - 1) // 3 + 1
    return debut.year, debut.month


def xml_releve(company, d):
    from xml.sax.saxutils import escape

    def el(tag, v):
        return f"<{tag}>{escape(str(v if v is not None else ''))}</{tag}>"

    def m(v):
        return f"{D(v):.2f}"

    annee, periode = _periode_edi(d)
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<DeclarationReleveDeduction>",
           el("identifiantFiscal", (company.identifiant_fiscal or "").strip()), el("annee", annee), el("periode", periode),
           el("regime", d.get("regime") or ("2" if d.get("periodicite") == "trimestrielle" else "1")), "<releveDeductions>"]
    for i, r in enumerate(d["deductible"]["releve"], start=1):
        out.append("<rd>" + "".join([
            el("ord", i), el("num", r["numero_facture"]), el("des", (r.get("designation") or "")[:250]),
            el("mht", m(r["base_ht"])), el("tva", m(r["tva"])), el("ttc", m(r["ttc"])),
            "<refF>" + el("if", r.get("if") or "") + el("nom", (r.get("fournisseur") or "")[:250]) + el("ice", r.get("ice") or "") + "</refF>",
            el("tx", m(r["taux"])), "<mp>" + el("id", r.get("mode_code") or "7") + "</mp>",
            el("dpai", str(r.get("date_paiement") or "")[:10]), el("dfac", str(r.get("date_facture") or "")[:10]),
        ]) + "</rd>")
    out += ["</releveDeductions>", "</DeclarationReleveDeduction>"]
    return "\n".join(out)


def zip_releve(company, data):
    import zipfile
    d = jsonable(data)
    annee, periode = _periode_edi(d)
    nom = f"RD_{(company.identifiant_fiscal or 'IF').strip()}_{annee}_{periode:02d}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{nom}.xml", xml_releve(company, d).encode("utf-8"))
    resp = HttpResponse(buf.getvalue(), content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{nom}.zip"'
    return resp
