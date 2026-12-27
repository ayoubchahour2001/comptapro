"""
Importation et exportation Excel des écritures (§11, §12).

Import en deux temps :
  1. /imports/preview/  : lecture du fichier, détection des colonnes, contrôles ligne par ligne
     (colonnes manquantes, dates, comptes, montants, équilibre par pièce, doublons, lignes vides,
     journal différent de celui choisi, dates hors période / exercice clôturé).
  2. /imports/commit/   : même fichier + lignes exclues → création des écritures (tout ou rien).

Formats : XLSX et CSV (séparateur ; ou ,). Les fichiers .xls doivent être réenregistrés en .xlsx.
Le fichier exporté a les mêmes colonnes que le modèle d'import (aller-retour sans perte).
"""
import csv
import datetime
import io
import re
import unicodedata
from collections import OrderedDict
from decimal import Decimal

from django.db import transaction
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import log_action
from apps.chart.models import Account
from apps.core.mixins import resolve_company
from apps.core.permissions import has_perm

from . import services
from .models import ZERO, Ecriture, Journal, LigneEcriture

MAX_SIZE = 10 * 1024 * 1024
MAX_ROWS = 50000

COLUMNS = OrderedDict([
    ("date", ("Date", {"date", "datepiece", "dateecriture"})),
    ("piece", ("Pièce", {"piece", "pieces", "numeropiece", "numpiece", "npiece", "nopiece", "ndepiece"})),
    ("compte", ("Compte", {"compte", "comptegeneral", "numerocompte", "ncompte", "general"})),
    ("auxiliaire", ("Auxiliaire", {"auxiliaire", "tiers", "compteauxiliaire", "comptetiers", "codetiers"})),
    ("libelle", ("Libellé", {"libelle", "designation", "intitule", "libelleecriture"})),
    ("debit", ("Débit", {"debit", "montantdebit"})),
    ("credit", ("Crédit", {"credit", "montantcredit"})),
    ("reference", ("Référence", {"reference", "ref", "referencefacture"})),
    ("echeance", ("Échéance", {"echeance", "dateecheance"})),
    ("journal", ("Journal", {"journal", "codejournal"})),
])
REQUIRED = ["date", "piece", "compte", "debit", "credit"]


class _SemiColon(csv.excel):
    delimiter = ";"


def _norm(text):
    t = unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


def _check_perm(request, company, code):
    if not has_perm(request.user, company, code):
        raise PermissionDenied("Vous n'avez pas les droits nécessaires pour cette opération.")


# ---------------------------------------------------------------- Lecture du fichier

def read_rows(upload):
    """Retourne (en-têtes, [(n° ligne Excel, [valeurs])])."""
    name = (upload.name or "").lower()
    if upload.size > MAX_SIZE:
        raise ValidationError({"fichier": "Fichier trop volumineux (10 Mo maximum)."})
    if name.endswith(".xls"):
        raise ValidationError({"fichier": "Format .xls non pris en charge : enregistrez le fichier en .xlsx depuis Excel."})
    if name.endswith(".xlsx") or name.endswith(".xlsm"):
        try:
            wb = load_workbook(upload, read_only=True, data_only=True)
        except Exception:
            raise ValidationError({"fichier": "Fichier Excel illisible ou corrompu."})
        ws = wb.worksheets[0]
        rows = [(i, list(r)) for i, r in enumerate(ws.iter_rows(values_only=True), start=1)]
    elif name.endswith(".csv") or name.endswith(".txt"):
        raw = upload.read()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
        except csv.Error:
            dialect = _SemiColon
        rows = [(i, r) for i, r in enumerate(csv.reader(io.StringIO(text), dialect), start=1)]
    else:
        raise ValidationError({"fichier": "Format non pris en charge : utilisez .xlsx ou .csv."})
    # première ligne non vide = en-têtes
    while rows and not any(v not in (None, "") for v in rows[0][1]):
        rows.pop(0)
    if not rows:
        raise ValidationError({"fichier": "Le fichier est vide."})
    if len(rows) > MAX_ROWS:
        raise ValidationError({"fichier": f"Trop de lignes ({len(rows)}). Maximum : {MAX_ROWS}."})
    return rows


def col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def map_columns(headers):
    mapping = {}
    for idx, h in enumerate(headers):
        key = _norm(h)
        for col, (_, aliases) in COLUMNS.items():
            if key in aliases and col not in mapping:
                mapping[col] = idx
    return mapping


def parse_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, (int, float)) and 20000 < value < 80000:  # numéro de série Excel
        return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(value))
    s = str(value).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date incorrecte « {s} » (attendu JJ/MM/AAAA)")


def _code(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip().upper()


# ---------------------------------------------------------------- Analyse

def analyse(company, journal, upload, date_debut=None, date_fin=None, exclude=(), mapping=None, en_tetes=True):
    """
    journal : Journal choisi, ou None = « selon la colonne Journal du fichier ».
    mapping : {champ: index de colonne} choisi par l'utilisateur ; sinon détection automatique des en-têtes.
    """
    all_rows = read_rows(upload)
    ncols = max(len(r) for _, r in all_rows[:200])
    if en_tetes:
        headers, rows = all_rows[0][1], all_rows[1:]
        labels = [str(h).strip() if h not in (None, "") else f"Colonne {col_letter(i)}" for i, h in enumerate(headers)]
    else:
        headers, rows = [None] * ncols, all_rows
        labels = []
    labels += [f"Colonne {col_letter(i)}" for i in range(len(labels), ncols)]
    if mapping:
        mapping = {k: int(v) for k, v in mapping.items() if k in COLUMNS and v not in (None, "", -1, "-1")}
    else:
        mapping = map_columns(headers)
    required = REQUIRED + (["journal"] if journal is None else [])
    missing = [COLUMNS[c][0] for c in required if c not in mapping]
    result = {
        "entetes": labels,
        "apercu": [[("" if v is None else (v.strftime("%d/%m/%Y") if hasattr(v, "strftime") else str(v)))
                    for v in r] + [""] * (ncols - len(r)) for _, r in rows[:6]],
        "mapping": mapping,
        "champs": [{"code": k, "label": v[0], "obligatoire": k in required} for k, v in COLUMNS.items()],
        "colonnes_detectees": [COLUMNS[c][0] for c in mapping],
        "colonnes_manquantes": missing, "lignes": [], "infos": [], "pieces": [],
    }
    if missing:
        result["erreur_globale"] = f"Colonnes obligatoires manquantes : {', '.join(missing)}."
        return result

    accounts = {a.numero: a for a in Account.objects.filter(company=company).select_related("compte_collectif")}
    journaux = {j.code: j for j in Journal.objects.filter(company=company)}
    L = company.longueur_comptes
    get = lambda r, c: (r[mapping[c]] if c in mapping and mapping[c] < len(r) else None)  # noqa: E731
    fy_cache = {}
    lignes = []
    vides = 0
    for n, r in rows:
        if not any(v not in (None, "") for v in r):
            vides += 1
            continue
        line = {"ligne": n, "erreurs": [], "avertissements": [], "exclue": n in exclude}
        # Date
        try:
            d = parse_date(get(r, "date"))
            if d is None:
                line["erreurs"].append("date manquante")
        except ValueError as exc:
            d = None
            line["erreurs"].append(str(exc))
        line["date"] = d.isoformat() if d else str(get(r, "date") or "")
        line["_date"] = d
        # Pièce
        piece = _code(get(r, "piece"))
        line["piece"] = piece
        if not piece:
            line["erreurs"].append("numéro de pièce manquant")
        # Journal
        jcode = _code(get(r, "journal"))
        if journal is not None:
            if jcode and jcode != journal.code:
                line["erreurs"].append(f"le fichier indique le journal {jcode}, différent du journal choisi {journal.code}")
            line["_journal"] = journal
        else:
            j = journaux.get(jcode)
            if not jcode:
                line["erreurs"].append("journal manquant")
            elif j is None:
                line["erreurs"].append(f"journal {jcode} inexistant (créez-le dans Gestion des journaux)")
            elif not j.est_actif or j.type_journal == Journal.ANOUVEAUX:
                line["erreurs"].append(f"journal {jcode} non utilisable en import")
                j = None
            line["_journal"] = j
        line["journal"] = line["_journal"].code if line.get("_journal") else jcode
        # Comptes
        compte_v, aux_v = _code(get(r, "compte")), _code(get(r, "auxiliaire"))
        line["compte"], line["auxiliaire"] = compte_v, aux_v
        compte = accounts.get(compte_v)
        if compte is None and compte_v.isdigit() and L and len(compte_v) < L:
            compte = accounts.get(compte_v.ljust(L, "0"))
        aux = accounts.get(aux_v) if aux_v else None
        if compte is not None and compte.type_compte == Account.AUXILIAIRE:
            aux, compte = compte, compte.compte_collectif
        if not compte_v:
            line["erreurs"].append("compte manquant")
        elif compte is None:
            line["erreurs"].append(f"compte {compte_v} inexistant dans le plan de la société")
        elif not compte.est_actif:
            line["erreurs"].append(f"compte {compte.numero} désactivé")
        if aux_v and aux is None:
            line["erreurs"].append(f"tiers {aux_v} inexistant")
        if compte is not None and compte.type_collectif and aux is None:
            line["erreurs"].append(f"compte auxiliaire (tiers) obligatoire sur le collectif {compte.numero}")
        if compte is not None and aux is not None and aux.compte_collectif_id != compte.id:
            line["erreurs"].append(f"le tiers {aux.numero} n'est pas rattaché au compte {compte.numero}")
        line["compte_resolu"] = compte.numero if compte else None
        line["_compte"], line["_aux"] = compte, aux
        # Montants
        try:
            debit, credit = services.to_decimal(get(r, "debit")), services.to_decimal(get(r, "credit"))
            if debit < 0 or credit < 0:
                line["erreurs"].append("montant négatif")
            if debit and credit:
                line["erreurs"].append("débit et crédit renseignés sur la même ligne")
            if not debit and not credit:
                line["erreurs"].append("montant nul ou absent")
        except ValueError as exc:
            debit = credit = ZERO
            line["erreurs"].append(str(exc).lower())
        line["debit"], line["credit"] = str(debit), str(credit)
        line["_debit"], line["_credit"] = debit, credit
        line["libelle"] = str(get(r, "libelle") or "").strip()[:200]
        line["reference"] = str(get(r, "reference") or "").strip()[:60]
        try:
            line["_echeance"] = parse_date(get(r, "echeance"))
        except ValueError as exc:
            line["_echeance"] = None
            line["erreurs"].append("échéance : " + str(exc))
        # Période et exercice
        if d:
            if (date_debut and d < date_debut) or (date_fin and d > date_fin):
                line["erreurs"].append("date hors de la période choisie")
            if d not in fy_cache:
                fy_cache[d] = services.fiscal_year_for(company, d)
            fy = fy_cache[d]
            if fy is None:
                line["erreurs"].append("aucun exercice ne couvre cette date")
            elif fy.est_cloture:
                line["erreurs"].append(f"l'{fy} est clôturé")
            line["_fy"] = fy
        lignes.append(line)

    if vides:
        result["infos"].append(f"{vides} ligne(s) vide(s) ignorée(s).")

    # Regroupement par pièce et contrôles d'équilibre / doublons
    pieces = OrderedDict()
    for line in lignes:
        if line["exclue"] or not line["piece"]:
            continue
        pieces.setdefault((line["journal"], line["piece"]), []).append(line)
    for (jcode, piece), ls in pieces.items():
        td = sum((x["_debit"] for x in ls), ZERO)
        tc = sum((x["_credit"] for x in ls), ZERO)
        dates = {x["_date"] for x in ls if x["_date"]}
        if len(ls) < 2:
            ls[0]["erreurs"].append(f"la pièce {piece} n'a qu'une ligne")
        if td != tc:
            for x in ls:
                x["erreurs"].append(f"pièce {piece} déséquilibrée (débit {services.fr(td)} ≠ crédit {services.fr(tc)})")
        if len(dates) > 1:
            for x in ls:
                x["erreurs"].append(f"pièce {piece} : plusieurs dates différentes")
        fy = ls[0].get("_fy")
        jj = ls[0].get("_journal")
        if fy and jj and Ecriture.objects.filter(company=company, journal=jj, fiscal_year=fy,
                                                 numero_piece__iexact=piece).exists():
            for x in ls:
                x["avertissements"].append(f"doublon possible : la pièce {piece} existe déjà dans {jj.code}")
        result["pieces"].append({"journal": jcode, "piece": piece, "lignes": len(ls), "total_debit": str(td),
                                 "total_credit": str(tc), "equilibree": td == tc})

    kept = [x for x in lignes if not x["exclue"]]
    result["nb_lignes"] = len(lignes)
    result["nb_exclues"] = len(lignes) - len(kept)
    result["nb_erreurs"] = sum(1 for x in kept if x["erreurs"])
    result["nb_avertissements"] = sum(1 for x in kept if x["avertissements"])
    result["total_debit"] = str(sum((x["_debit"] for x in kept), ZERO))
    result["total_credit"] = str(sum((x["_credit"] for x in kept), ZERO))
    result["_pieces"] = pieces
    result["lignes"] = lignes
    return result


def _public(result):
    out = {k: v for k, v in result.items() if not k.startswith("_")}
    out["lignes"] = [{k: v for k, v in x.items() if not k.startswith("_")} for x in result["lignes"]]
    return out


def _params(request):
    company = resolve_company(request)
    upload = request.FILES.get("fichier")
    if upload is None:
        raise ValidationError({"fichier": "Aucun fichier reçu."})
    jv = request.data.get("journal")
    if jv == "fichier":
        journal = None
    else:
        journal = Journal.objects.filter(company=company, pk=jv).first() if str(jv or "").isdigit() else None
        if journal is None:
            raise ValidationError({"journal": "Choisissez le journal de destination."})
    def d(k):
        v = request.data.get(k)
        try:
            return datetime.date.fromisoformat(v) if v else None
        except ValueError:
            raise ValidationError({k: "Date invalide."})
    exclude = {int(x) for x in str(request.data.get("exclure") or "").split(",") if x.strip().isdigit()}
    import json
    try:
        mapping = json.loads(request.data.get("mapping") or "null")
    except ValueError:
        raise ValidationError({"mapping": "Correspondance des colonnes invalide."})
    en_tetes = str(request.data.get("en_tetes", "1")).lower() not in ("0", "false", "non")
    return company, journal, upload, d("date_debut"), d("date_fin"), exclude, mapping, en_tetes


class PreviewView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        company, journal, upload, dd, df, exclude, mapping, en_tetes = _params(request)
        _check_perm(request, company, "ecriture.importer")
        return Response(_public(analyse(company, journal, upload, dd, df, exclude, mapping, en_tetes)))


class CommitView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        company, journal, upload, dd, df, exclude, mapping, en_tetes = _params(request)
        _check_perm(request, company, "ecriture.importer")
        valider = str(request.data.get("valider", "")).lower() in ("1", "true", "oui")
        if valider:
            _check_perm(request, company, "ecriture.valider")
        result = analyse(company, journal, upload, dd, df, exclude, mapping, en_tetes)
        if result.get("erreur_globale") or result.get("nb_erreurs"):
            raise ValidationError({"detail": "Le fichier contient encore des erreurs : corrigez-les ou excluez "
                                             "les lignes concernées avant d'importer.", "rapport": _public(result)})
        created = 0
        with transaction.atomic():
            for (_, piece), ls in result["_pieces"].items():
                services.save_ecriture(
                    company=company, user=request.user, journal=ls[0]["_journal"], date=ls[0]["_date"], numero_piece=piece,
                    reference=ls[0]["reference"], libelle=ls[0]["libelle"], valider=valider,
                    source=Ecriture.IMPORT,
                    lignes=[{"compte": x["_compte"], "compte_auxiliaire": x["_aux"], "libelle": x["libelle"],
                             "debit": x["_debit"], "credit": x["_credit"], "echeance": x["_echeance"],
                             "piece": piece} for x in ls],
                )
                created += 1
        log_action(request=request, company=company, action="ecriture.import", instance=journal,
                   new={"journal": journal.code if journal else "selon le fichier", "fichier": upload.name, "ecritures": created, "lignes": result["nb_lignes"] - result["nb_exclues"],
                        "lignes_exclues": result["nb_exclues"], "validees": valider})
        return Response({"ecritures_creees": created, "lignes": result["nb_lignes"] - result["nb_exclues"]},
                        status=201)


# ---------------------------------------------------------------- Excel : styles communs

HEAD_FILL = PatternFill("solid", fgColor="0F2624")
HEAD_FONT = Font(bold=True, color="F5EFE1")
AMOUNT_FMT = "#,##0.00"
DATE_FMT = "DD/MM/YYYY"


def style_header(ws, widths):
    for i, w in enumerate(widths, start=1):
        c = ws.cell(row=1, column=i)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(vertical="center")
        ws.column_dimensions[c.column_letter].width = w
    ws.freeze_panes = "A2"


def xlsx_response(wb, filename):
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


EXPORT_HEADERS = ["Date", "Journal", "Pièce", "Compte", "Auxiliaire", "Libellé", "Débit", "Crédit",
                  "Référence", "Échéance", "Statut"]
EXPORT_WIDTHS = [12, 9, 14, 12, 12, 40, 14, 14, 16, 12, 11]


class TemplateView(APIView):
    """Modèle Excel vierge avec deux exemples (§11.3)."""

    def get(self, request):
        wb = Workbook()
        ws = wb.active
        ws.title = "Écritures"
        ws.append(EXPORT_HEADERS[:-1])
        style_header(ws, EXPORT_WIDTHS[:-1])
        today = datetime.date.today()
        rows = [
            (today, "VE", "FV0001", "34210000", "C0001", "Facture client A", 12000, None, "F-2026-001", None),
            (today, "VE", "FV0001", "71240000", None, "Prestation de services", None, 10000, "F-2026-001", None),
            (today, "VE", "FV0001", "44550000", None, "TVA facturée 20 %", None, 2000, "F-2026-001", None),
        ]
        for r in rows:
            ws.append(list(r))
        for row in ws.iter_rows(min_row=2):
            row[0].number_format = DATE_FMT
            row[6].number_format = row[7].number_format = AMOUNT_FMT
        notes = wb.create_sheet("Mode d'emploi")
        for line in [
            "Une ligne = une ligne d'écriture. Les lignes portant le même numéro de pièce forment une écriture.",
            "Colonnes obligatoires : Date, Pièce, Compte, Débit, Crédit.",
            "Colonnes facultatives : Auxiliaire (code tiers), Libellé, Référence, Échéance, Journal.",
            "Dates au format JJ/MM/AAAA. Montants positifs, virgule ou point décimal acceptés.",
            "Chaque pièce doit être équilibrée : total débit = total crédit.",
            "Un compte collectif (clients, fournisseurs) exige un code tiers dans la colonne Auxiliaire.",
            "Si la société impose 8 chiffres, 342100 est complété automatiquement en 34210000.",
            "Les exemples de comptes et de taux sont illustratifs et doivent être adaptés à la société.",
        ]:
            notes.append([line])
        notes.column_dimensions["A"].width = 110
        return xlsx_response(wb, "modele_import_ecritures.xlsx")


class ExportView(APIView):
    """Export Excel des écritures, mêmes colonnes que le modèle d'import (§12)."""

    def get(self, request):
        company = resolve_company(request)
        _check_perm(request, company, "ecriture.exporter")
        p = request.query_params
        qs = (LigneEcriture.objects.filter(company=company)
              .select_related("ecriture__journal", "compte", "compte_auxiliaire")
              .order_by("ecriture__date", "ecriture__journal__code", "ecriture__numero_piece", "ecriture_id", "ordre"))
        journals = []
        if p.get("journal"):
            ids = [int(x) for x in p["journal"].split(",") if x.isdigit()]
            qs = qs.filter(ecriture__journal_id__in=ids)
            journals = list(Journal.objects.filter(company=company, pk__in=ids))
        if p.get("fiscal_year"):
            qs = qs.filter(ecriture__fiscal_year_id=p["fiscal_year"])
        if p.get("date_debut"):
            qs = qs.filter(ecriture__date__gte=p["date_debut"])
        if p.get("date_fin"):
            qs = qs.filter(ecriture__date__lte=p["date_fin"])
        if p.get("statut"):
            qs = qs.filter(ecriture__statut=p["statut"])

        wb = Workbook()
        ws = wb.active
        ws.title = "Écritures"
        ws.append(EXPORT_HEADERS)
        style_header(ws, EXPORT_WIDTHS)
        for l in qs.iterator():
            e = l.ecriture
            ws.append([e.date, e.journal.code, e.numero_piece, l.compte.numero,
                       l.compte_auxiliaire.numero if l.compte_auxiliaire else None, l.libelle,
                       float(l.debit) if l.debit else None, float(l.credit) if l.credit else None,
                       e.reference or None, l.echeance, e.get_statut_display()])
            row = ws.max_row
            ws.cell(row=row, column=1).number_format = DATE_FMT
            ws.cell(row=row, column=10).number_format = DATE_FMT
            ws.cell(row=row, column=7).number_format = AMOUNT_FMT
            ws.cell(row=row, column=8).number_format = AMOUNT_FMT

        code = journals[0].code if len(journals) == 1 else "ECRITURES"
        dd, df = p.get("date_debut", ""), p.get("date_fin", "")
        if dd and df and dd[:7] == df[:7]:
            suffix = f"{dd[:4]}_{dd[5:7]}"
        elif dd and df and dd[:4] == df[:4]:
            suffix = dd[:4]
        else:
            suffix = f"{dd or 'debut'}_{df or 'fin'}".replace("-", "")
        log_action(request=request, company=company, action="ecriture.export",
                   new={"journal": code, "du": dd, "au": df, "lignes": ws.max_row - 1})
        return xlsx_response(wb, f"{code}_{suffix}.xlsx")
