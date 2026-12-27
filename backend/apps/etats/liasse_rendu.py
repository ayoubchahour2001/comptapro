"""
Édition de la liasse fiscale marocaine (modèle normal) au format des classeurs de liasse
utilisés par les cabinets : un onglet par tableau (ACTIF, PASSIF, CPC, T04…).

Présentation de chaque tableau (Excel et PDF identiques) :
  - « Tableau n°1 » en haut à gauche, raison sociale et IF en haut à droite ;
  - intitulé centré souligné, « (modèle normal) », « Exercice clos le … » ;
  - en-têtes sur deux niveaux (EXERCICE : Brut / Amortissements et provisions / Net ; EXERCICE PRÉCÉDENT : Net) ;
  - libellés de section écrits lettre par lettre dans la colonne de gauche (A C T I F …) ;
  - postes soulignés en gras avec leurs montants, lignes de détail précédées de « * » ;
  - cases sans objet hachurées en gris, totaux en gras, montants à deux décimales (0,00).
"""
import io
from decimal import Decimal

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (BaseDocTemplate, Flowable, Frame, NextPageTemplate, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

NATURE = {"auto": "Calculé", "manuel": "À compléter", "mixte": "Calculé + à compléter"}

# Présentation propre à certains tableaux : colonnes masquées, libellés, en-têtes de groupe (libellé, nb colonnes)
PRESENTATION = {
    "T1": {"masquer": [0], "labels": ["ACTIF", "Brut", "Amortissements et provisions", "Net", "Net"],
           "groupes": [(None, 1), ("EXERCICE", 3), ("EXERCICE PRÉCÉDENT", 1)]},
    "T2": {"masquer": [0], "labels": ["PASSIF", "EXERCICE", "EXERCICE PRÉCÉDENT"]},
    "T3": {"labels": ["", "NATURE", "Propres à l'exercice\n1", "Concernant les exercices précédents\n2",
                      "Totaux de l'exercice\n3 = 1 + 2", "Totaux de l'exercice précédent\n4"],
           "groupes": [(None, 2), ("OPÉRATIONS", 2), (None, 1), (None, 1)]},
}
ONGLETS = {"ID": "IDENT", "T1": "ACTIF", "T2": "PASSIF", "T3": "CPC"}


def onglet(t):
    return ONGLETS.get(t["code"], f"T{t['numero']:02d}")


def fmt(v, zero=True):
    """1 250,50 — « 0,00 » pour un montant nul (comme le modèle) sauf zero=False."""
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):
        v = Decimal(str(v))
    if isinstance(v, Decimal):
        if v == 0 and not zero:
            return ""
        s = f"{abs(v):,.2f}".replace(",", " ").replace(".", ",")
        return ("-" if v < 0 else "") + s
    return str(v)


def _mois(fy):
    return (fy.date_fin.year - fy.date_debut.year) * 12 + fy.date_fin.month - fy.date_debut.month + 1


def _devise(company):
    return {"MAD": "dirhams", "EUR": "euros", "USD": "dollars US"}.get(company.devise, company.devise)


def preparer(t, lignes_rendues):
    """Applique la présentation : colonnes visibles, libellés, groupes ; renvoie un dict prêt à éditer."""
    pres = PRESENTATION.get(t["code"], {})
    masque = set(pres.get("masquer", []))
    vis = [i for i in range(len(t["colonnes"])) if i not in masque]
    labels = pres.get("labels") or [t["colonnes"][i]["label"] for i in vis]
    types = [t["colonnes"][i]["type"] for i in vis]
    desig = next((k for k, i in enumerate(vis) if types[k] == "texte"
                  and not t["colonnes"][i]["label"].startswith("Réf") and t["colonnes"][i]["label"] != ""), 0)
    rows = [([cells[i] for i in vis], style, v) for cells, style, v in lignes_rendues(t)]
    has_v = any(v for _, _, v in rows)
    # lettres empilées (A C T I F …) ou, si le libellé est trop long pour le bloc, texte vertical
    vcol, vspans = [""] * len(rows), []
    if has_v:
        k = 0
        while k < len(rows):
            v = rows[k][2]
            j = k
            while j + 1 < len(rows) and rows[j + 1][2] == v:
                j += 1
            if v:
                chars = []
                for w, word in enumerate(v.upper().split()):
                    if w:
                        chars.append("")
                    chars += list(word)
                n = j - k + 1
                if len(chars) <= n:
                    top = k + (n - len(chars)) // 2
                    for x, ch in enumerate(chars):
                        vcol[top + x] = ch
                else:
                    vspans.append((k, j, v.upper()))
            k = j + 1
    return {"labels": labels, "types": types, "rows": rows, "has_v": has_v, "vcol": vcol, "vspans": vspans,
            "groupes": pres.get("groupes"), "desig": desig}


def _texte(val, style, is_desig):
    txt = fmt(val)
    if not txt:
        return ""
    if is_desig and style == "":
        return "* " + txt
    return txt


# =========================================================================== PDF

class VText(Flowable):
    """Libellé vertical (rotation 90°) quand il est trop long pour être écrit lettre par lettre."""

    def __init__(self, text, span_h, size=7):
        super().__init__()
        self.text, self.span_h, self.size = text, span_h, size

    def wrap(self, aw, ah):
        self.aw = aw
        return aw, 1

    def draw(self):
        c = self.canv
        size = self.size
        while size > 4.5 and stringWidth(self.text, "Times-Bold", size) > self.span_h - 4:
            size -= 0.3
        c.saveState()
        c.setFont("Times-Bold", size)
        c.translate(self.aw / 2 + size / 3, 0.5)
        c.rotate(90)
        c.drawCentredString(0, 0, self.text)
        c.restoreState()


def _widths(p, width):
    types = p["types"]
    vcol = 5.5 * mm if p["has_v"] else 0
    avail = width - vcol
    n_m = sum(1 for t in types if t == "montant")
    money = min(31 * mm, max(18 * mm, avail * 0.58 / max(1, n_m))) if n_m else 0
    rest = avail - money * n_m
    weights = []
    for k, ty in enumerate(types):
        if ty == "texte":
            lab = p["labels"][k]
            weights.append(0.12 if (lab in ("", "Réf.") or len(lab) <= 4) and k != p["desig"] else
                           (1.0 if k == p["desig"] else 0.55))
    tot = sum(weights) or 1
    out, wi = [], 0
    for ty in types:
        if ty == "montant":
            out.append(money)
        else:
            out.append(rest * weights[wi] / tot)
            wi += 1
    return ([vcol] if p["has_v"] else []) + out


def _entete_pdf(company, fy, t, width, st):
    num = f"Tableau n°{t['numero']}" if t["numero"] else ""
    top = Table([[Paragraph(f"<b>{num}</b>", st["l"]),
                  Paragraph(f"<b>{company.raison_sociale}</b><br/><b>IF : {company.identifiant_fiscal or '—'}</b>"
                            f" — ICE : {company.ice or '—'}", st["r"])]],
                colWidths=[width * 0.4, width * 0.6])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    out = [top, Paragraph(f"<u><b>{t['titre'].upper()}</b></u>", st["titre"]),
           Paragraph("(modèle normal)", st["sous"])]
    info = Table([[Paragraph(f"Exercice du {fy.date_debut:%d/%m/%Y} au {fy.date_fin:%d/%m/%Y} "
                             f"({_mois(fy)} mois) — montants en {_devise(company)}", st["l"]),
                   Paragraph(f"<b>Exercice clos le : {fy.date_fin:%d/%m/%Y}</b>", st["r"])]],
                 colWidths=[width * 0.6, width * 0.4])
    info.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return out + [info]


def _grille_pdf(p, width, st):
    types, has_v = p["types"], p["has_v"]
    widths = _widths(p, width)
    off = 1 if has_v else 0
    ncol = len(widths)
    data = []
    sty = [("FONT", (0, 0), (-1, -1), "Times-Roman", 7.6), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
           ("LINEBEFORE", (0, 0), (-1, -1), 0.5, colors.black), ("LINEAFTER", (0, 0), (-1, -1), 0.5, colors.black),
           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#9A9A9A")),
           ("BOX", (0, 0), (-1, -1), 1.1, colors.black),
           ("TOPPADDING", (0, 0), (-1, -1), 1.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
           ("LEFTPADDING", (0, 0), (-1, -1), 2.5), ("RIGHTPADDING", (0, 0), (-1, -1), 2.5)]
    head_rows = 2 if p["groupes"] else 1

    def hp(lab):
        return Paragraph(f"<b>{lab}</b>".replace("\n", "<br/>"), st["h"])

    if p["groupes"]:
        r0, r1 = [""] * ncol, [""] * ncol
        c = off
        for lab, span in p["groupes"]:
            if lab:
                r0[c] = hp(lab)
                sty += [("SPAN", (c, 0), (c + span - 1, 0)), ("LINEBELOW", (c, 0), (c + span - 1, 0), 0.5, colors.black)]
                for k in range(span):
                    r1[c + k] = hp(p["labels"][c - off + k])
            else:
                for k in range(span):
                    r0[c + k] = hp(p["labels"][c - off + k])
                    sty.append(("SPAN", (c + k, 0), (c + k, 1)))
            c += span
        if has_v:
            sty.append(("SPAN", (0, 0), (0, 1)))
        data += [r0, r1]
    else:
        data.append(([""] if has_v else []) + [hp(l) for l in p["labels"]])
    sty.append(("LINEBELOW", (0, head_rows - 1), (-1, head_rows - 1), 1.1, colors.black))
    for i, ty in enumerate(types):
        if ty == "montant":
            sty.append(("ALIGN", (i + off, head_rows), (i + off, -1), "RIGHT"))
    for k, (cells, style, v) in enumerate(p["rows"]):
        r = head_rows + k
        line = [Paragraph(f"<b>{p['vcol'][k]}</b>", st["v"])] if has_v else []
        for i, val in enumerate(cells):
            if val is None:
                line.append("")
                sty.append(("BACKGROUND", (i + off, r), (i + off, r), colors.HexColor("#BDBDBD")))
            elif types[i] == "texte":
                txt = _texte(val, style, i == p["desig"])
                if not txt:
                    line.append("")
                    continue
                if style in ("sub", "section"):
                    txt = f"<u><b>{txt}</b></u>" if i == p["desig"] else f"<b>{txt}</b>"
                elif style == "total":
                    txt = f"<b>{txt}</b>"
                line.append(Paragraph(txt, st["tot"] if style == "total" and i == p["desig"] else st["c"]))
            else:
                line.append(fmt(val))
        data.append(line)
        if style == "sub":
            sty += [("LINEABOVE", (off, r), (-1, r), 1.0, colors.black), ("FONT", (off, r), (-1, r), "Times-Bold", 7.6)]
        elif style == "total":
            sty += [("LINEABOVE", (off, r), (-1, r), 1.0, colors.black), ("LINEBELOW", (off, r), (-1, r), 1.0, colors.black),
                    ("FONT", (off, r), (-1, r), "Times-Bold", 7.8)]
        elif style == "section":
            sty.append(("LINEABOVE", (off, r), (-1, r), 1.0, colors.black))
        elif style == "saisie":
            sty.append(("BACKGROUND", (off, r), (-1, r), colors.HexColor("#FFFDF0")))
    for a, b, v in p["vspans"]:
        data[head_rows + a][0] = VText(v, (b - a + 1) * 10.4)
        sty.append(("SPAN", (0, head_rows + a), (0, head_rows + b)))
    if has_v:  # séparation des blocs de la colonne de gauche
        prev = None
        for k, (_, _, v) in enumerate(p["rows"]):
            if v != prev and k:
                sty.append(("LINEABOVE", (0, head_rows + k), (-1, head_rows + k), 1.1, colors.black))
            prev = v
    if len(data) == head_rows:
        data.append([""] * ncol)
    tab = Table(data, colWidths=widths, repeatRows=head_rows)
    tab.setStyle(TableStyle(sty))
    return tab


def liasse_pdf(company, fy, tables, lignes_rendues):
    buf = io.BytesIO()
    margin = 9 * mm

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Times-Italic", 7)
        w = canvas._pagesize[0]
        canvas.drawString(margin, 5 * mm, f"{company.raison_sociale} — liasse fiscale {fy.code} — "
                                          "document de travail à faire valider par l'expert-comptable")
        canvas.drawRightString(w - margin, 5 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    P, Lp = A4, landscape(A4)
    doc = BaseDocTemplate(buf, pagesize=P, title=f"Liasse fiscale {company.raison_sociale} {fy.code}")
    frame = dict(leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="P", pagesize=P, onPage=footer,
                     frames=[Frame(margin, margin, P[0] - 2 * margin, P[1] - 2 * margin, id="fp", **frame)]),
        PageTemplate(id="L", pagesize=Lp, onPage=footer,
                     frames=[Frame(margin, margin, Lp[0] - 2 * margin, Lp[1] - 2 * margin, id="fl", **frame)]),
    ])
    st = {
        "titre": ParagraphStyle("t", fontName="Times-Bold", fontSize=14, leading=17, alignment=1, spaceBefore=2),
        "sous": ParagraphStyle("s", fontName="Times-Bold", fontSize=9, leading=11, alignment=1, spaceAfter=2),
        "l": ParagraphStyle("l", fontName="Times-Roman", fontSize=8.5, leading=10.5),
        "r": ParagraphStyle("r", fontName="Times-Roman", fontSize=8.5, leading=10.5, alignment=2),
        "c": ParagraphStyle("c", fontName="Times-Roman", fontSize=7.6, leading=8.8),
        "tot": ParagraphStyle("tot", fontName="Times-Bold", fontSize=7.8, leading=9, alignment=2),
        "h": ParagraphStyle("h", fontName="Times-Bold", fontSize=7.6, leading=8.8, alignment=1),
        "v": ParagraphStyle("v", fontName="Times-Bold", fontSize=7.6, leading=8.6, alignment=1),
        "note": ParagraphStyle("no", fontName="Times-Italic", fontSize=7.4, leading=9),
    }
    width = P[0] - 2 * margin
    story = _entete_pdf(company, fy, {"numero": 0, "titre": "Liasse fiscale — sommaire"}, width, st)
    som = [[Paragraph(f"<b>{h}</b>", st["h"]) for h in ("Onglet", "N°", "Intitulé du tableau", "Nature")]]
    for t in tables:
        som.append([onglet(t), t["numero"] or "—", Paragraph(t["titre"], st["c"]), NATURE[t["mode"]]])
    ts = Table(som, colWidths=[18 * mm, 12 * mm, width - 62 * mm, 32 * mm], repeatRows=1)
    ts.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Times-Roman", 8), ("GRID", (0, 0), (-1, -1), 0.4, colors.black),
                            ("BOX", (0, 0), (-1, -1), 1.1, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 1.1, colors.black),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (1, -1), "CENTER")]))
    story += [Spacer(1, 3 * mm), ts]
    for t in tables:
        p = preparer(t, lignes_rendues)
        land = len(p["types"]) > 6 or (len(p["types"]) > 4 and sum(ty == "texte" for ty in p["types"]) > 2)
        story += [NextPageTemplate("L" if land else "P"), PageBreak()]
        width = (Lp[0] if land else P[0]) - 2 * margin
        story += _entete_pdf(company, fy, t, width, st)
        story.append(_grille_pdf(p, width, st))
        if t.get("note"):
            story += [Spacer(1, 1.5 * mm), Paragraph(t["note"], st["note"])]
    doc.build(story)
    return HttpResponse(buf.getvalue(), content_type="application/pdf")


# =========================================================================== Excel (présentation « modèle Excel de la liasse »)

TNR = "Times New Roman"
THIN = Side(style="thin", color="000000")
HAIR = Side(style="hair", color="808080")
MED = Side(style="medium", color="000000")
X_HATCH = PatternFill(fill_type="gray125", fgColor="808080", bgColor="FFFFFF")
X_SAISIE = PatternFill("solid", fgColor="FFFDF2")
X_NUM = '#,##0.00'


def _box(ws, r1, c1, r2, c2, side=MED):
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = ws.cell(row=r, column=c)
            b = cell.border
            cell.border = Border(left=side if c == c1 else b.left, right=side if c == c2 else b.right,
                                 top=side if r == r1 else b.top, bottom=side if r == r2 else b.bottom)


def _f(bold=False, size=10, underline=False, italic=False):
    return Font(name=TNR, bold=bold, size=size, underline="single" if underline else None, italic=italic)


def drop_ref(t, rows):
    """La colonne « Réf. » est inutile quand chaque référence figure déjà dans le libellé : « … (A) »."""
    cols = t["colonnes"]
    if len(cols) < 2 or not cols[0]["label"].startswith("Réf") or cols[1]["type"] != "texte":
        return False
    for cells, _, _ in rows:
        r = str(cells[0] or "").strip()
        if r and f"({r})" not in str(cells[1] or ""):
            return False
    return True


def _lettres(label, n):
    """Libellé vertical écrit une lettre par ligne (ACTIF IMMOBILISÉ), centré ; None si pas assez de lignes."""
    mots = label.upper().split()
    seq = list(" ".join(mots))
    if len(seq) > n:
        seq = list("".join(mots))
    if len(seq) > n:
        return None
    pad = (n - len(seq)) // 2
    return [""] * pad + seq + [""] * (n - len(seq) - pad)


def _feuille(ws, company, fy, t, rows):
    types = [c["type"] for c in t["colonnes"]]
    has_v = any(v for _, _, v in rows)
    keep = [i for i in range(len(types)) if not (i == 0 and drop_ref(t, rows))]
    off = 1 if has_v else 0
    ncols = len(keep) + off
    colof = {i: k + 1 + off for k, i in enumerate(keep)}
    desig = 1 if 1 in colof and types[1] == "texte" else keep[0]
    last = get_column_letter(ncols)

    # --- bandeau --------------------------------------------------------------------
    num = f"Tableau n°{t['numero']}" if t["numero"] else "Pièce annexe"
    ws.cell(row=1, column=1, value=num).font = _f(True, 11)
    if ncols > 2:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=2)
    c = ws.cell(row=1, column=ncols, value=company.raison_sociale)
    c.font, c.alignment = _f(True, 11), Alignment(horizontal="right")
    if ncols >= 4:
        c = ws.cell(row=1, column=3, value=f"IF : {company.identifiant_fiscal or '—'}")
        c.font, c.alignment = _f(True, 11), Alignment(horizontal="center")
    else:  # tableau étroit : l'IF suit la raison sociale
        c.value = f"{company.raison_sociale} — IF : {company.identifiant_fiscal or '—'}"
    ws.merge_cells(f"A2:{last}2")
    c = ws["A2"]
    c.value, c.font, c.alignment = t["titre"].upper(), _f(True, 13, underline=True), Alignment(horizontal="center", wrap_text=True)
    ws.row_dimensions[2].height = 20 if len(t["titre"]) < 60 else 34
    if ncols >= 3:
        ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=ncols - 2 if ncols > 3 else 1)
    c = ws.cell(row=3, column=1, value=f"({t['ref']} — modèle normal)" if t["code"] not in ("T1", "T2", "T3") else "(modèle normal)")
    c.font, c.alignment = _f(True, 10), Alignment(horizontal="center")
    if ncols >= 2:
        c = ws.cell(row=3, column=max(1, ncols - 1), value="Exercice clos le :")
        c.font, c.alignment = _f(True), Alignment(horizontal="right")
    c = ws.cell(row=3, column=ncols, value=f"{fy.date_fin:%d/%m/%Y}")
    c.font = _f()
    ws.cell(row=4, column=1, value=f"Identifiant fiscal : {company.identifiant_fiscal or '—'}    ICE : {company.ice or '—'}"
                                    f"    Montants en {_devise(company)}").font = _f(italic=True, size=9)

    # --- en-têtes de colonnes (un ou deux niveaux) ------------------------------------------
    h1 = 6
    ent = t.get("entetes") or []
    h2 = h1 + (1 if ent else 0)
    covered = {}
    for e in ent:
        cols_e = [colof[i] for i in range(e["de"], e["a"] + 1) if i in colof]
        if not cols_e:
            continue
        ws.merge_cells(start_row=h1, start_column=cols_e[0], end_row=h1, end_column=cols_e[-1])
        cell = ws.cell(row=h1, column=cols_e[0], value=e["label"])
        cell.font, cell.alignment = _f(True), Alignment(horizontal="center", vertical="center", wrap_text=True)
        for cc in cols_e:
            covered[cc] = True
    for i in keep:
        cc = colof[i]
        lab = t["colonnes"][i].get("court", t["colonnes"][i]["label"])
        if ent and cc not in covered:
            ws.merge_cells(start_row=h1, start_column=cc, end_row=h2, end_column=cc)
            cell = ws.cell(row=h1, column=cc, value=lab)
        else:
            cell = ws.cell(row=h2, column=cc, value=lab)
        cell.font = _f(True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if has_v and ent:
        ws.merge_cells(start_row=h1, start_column=1, end_row=h2, end_column=1)
    for r in range(h1, h2 + 1):
        ws.row_dimensions[r].height = 30 if r == h2 else 28
        for cc in range(1, ncols + 1):
            ws.cell(row=r, column=cc).border = Border(left=THIN, right=THIN, top=MED if r == h1 else THIN,
                                                      bottom=MED if r == h2 else THIN)

    # --- lignes ---------------------------------------------------------------------
    start = h2 + 1
    groups = []
    for k, (cells, style, v) in enumerate(rows):
        r = start + k
        group_top = style in ("sub", "total") and (style == "total" or str(cells[0] or "").strip()
                                                    or str(cells[desig] or "").isupper())
        for i in keep:
            val = cells[i] if i < len(cells) else ""
            cell = ws.cell(row=r, column=colof[i])
            cell.border = Border(left=THIN, right=THIN, top=MED if group_top else HAIR, bottom=MED if style == "total" else HAIR)
            bold = style in ("section", "sub", "total")
            cell.font = _f(bold, underline=bold and style != "total" and i == desig and bool(str(cells[0] or "").strip() or style == "section"))
            if val is None:
                cell.fill = X_HATCH
                continue
            if style == "saisie":
                cell.fill = X_SAISIE
            if types[i] == "montant":
                if isinstance(val, (Decimal, int, float)):
                    cell.value = float(val)
                    cell.number_format = X_NUM
                elif str(val).strip():
                    cell.value = val
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                txt = "" if val in (None, "") else str(val)
                if i == desig and txt and style in ("", "saisie") and t["code"] in ("T1", "T2", "T3", "T4"):
                    txt = "* " + txt
                cell.value = txt or None
                cell.alignment = Alignment(wrap_text=True, vertical="center",
                                           horizontal="right" if style == "total" and i == desig else "left")
        if has_v:
            ws.cell(row=r, column=1).border = Border(left=MED, right=THIN)
            if groups and groups[-1][2] == v and v:
                groups[-1][1] = r
            else:
                groups.append([r, r, v])
    end = start + max(0, len(rows) - 1)
    for a, b, v in groups:
        if not v:
            continue
        seq = _lettres(v, b - a + 1)
        if seq:
            for k, ch in enumerate(seq):
                cell = ws.cell(row=a + k, column=1, value=ch or None)
                cell.font, cell.alignment = _f(True, 11), Alignment(horizontal="center", vertical="center")
        else:
            ws.merge_cells(start_row=a, start_column=1, end_row=b, end_column=1)
            cell = ws.cell(row=a, column=1, value=v.upper())
            cell.font = _f(True, 9)
            cell.alignment = Alignment(text_rotation=90, horizontal="center", vertical="center", wrap_text=True)
        for cc in range(1, ncols + 1):
            top = ws.cell(row=a, column=cc)
            top.border = Border(left=top.border.left, right=top.border.right, top=MED, bottom=top.border.bottom)
    _box(ws, h1, 1, end, ncols, MED)
    if t.get("note"):
        ws.cell(row=end + 2, column=1, value=t["note"]).font = _f(italic=True, size=9)

    # --- largeurs, impression ---------------------------------------------------------------
    if has_v:
        ws.column_dimensions["A"].width = 3.6
    for i in keep:
        letter = get_column_letter(colof[i])
        if types[i] == "montant":
            ws.column_dimensions[letter].width = 16
        elif i == desig:
            ws.column_dimensions[letter].width = 50
        elif t["colonnes"][i]["label"].startswith("Réf"):
            ws.column_dimensions[letter].width = 6
        else:
            ws.column_dimensions[letter].width = 26
    ws.page_setup.orientation = "landscape" if len(keep) > 6 else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    # bilan et CPC : une page comme le modèle ; autres tableaux : une page en largeur
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, (1 if t["code"] in ("T1", "T2", "T3") else 0)
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.3, right=0.3, top=0.4, bottom=0.5)
    ws.print_title_rows = f"{h1}:{h2}"
    ws.print_area = f"A1:{last}{end + (2 if t.get('note') else 0)}"
    ws.oddFooter.center.text = f"{company.raison_sociale} — exercice {fy.code} — &P / &N"
    ws.freeze_panes = ws.cell(row=start, column=1)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90


def liasse_xlsx(company, fy, tables, lignes_rendues):
    wb = Workbook()
    som = wb.active
    som.title = "SOMMAIRE"
    som["A1"] = company.raison_sociale
    som["A1"].font = _f(True, 12)
    som["A2"] = "LIASSE FISCALE — ÉTATS DE SYNTHÈSE (MODÈLE NORMAL)"
    som["A2"].font = _f(True, 13, underline=True)
    som["A3"] = (f"Exercice du {fy.date_debut:%d/%m/%Y} au {fy.date_fin:%d/%m/%Y} — IF {company.identifiant_fiscal or '—'}"
                 f" — ICE {company.ice or '—'} — montants en {_devise(company)}")
    som["A3"].font = _f(italic=True)
    hr = 5
    for c, h in enumerate(["Onglet", "N°", "Intitulé du tableau", "Nature"], start=1):
        cell = som.cell(row=hr, column=c, value=h)
        cell.font, cell.alignment = _f(True), Alignment(horizontal="center")
        cell.border = Border(left=THIN, right=THIN, top=MED, bottom=MED)
    for k, t in enumerate(tables, start=1):
        for c, v in enumerate([t["onglet"], t["numero"] or "—", t["titre"], NATURE[t["mode"]]], start=1):
            cell = som.cell(row=hr + k, column=c, value=v)
            cell.font = _f()
            cell.border = Border(left=THIN, right=THIN, top=HAIR, bottom=HAIR)
        link = som.cell(row=hr + k, column=1)
        link.hyperlink = f"#'{t['onglet']}'!A1"
        link.font = Font(name=TNR, color="1F4E79", underline="single", bold=True)
    _box(som, hr, 1, hr + len(tables), 4, MED)
    for c, w in zip("ABCD", (16, 6, 80, 22)):
        som.column_dimensions[c].width = w
    som.page_setup.paperSize = som.PAPERSIZE_A4
    som.page_setup.fitToWidth, som.page_setup.fitToHeight = 1, 0
    som.sheet_properties.pageSetUpPr.fitToPage = True
    som.sheet_view.showGridLines = False
    for t in tables:
        _feuille(wb.create_sheet(t["onglet"][:31]), company, fy, t, lignes_rendues(t))
    return wb
