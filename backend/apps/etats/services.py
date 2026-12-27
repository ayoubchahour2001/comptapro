"""Calcul des états : balance, grand livre, bilan, CPC, indicateurs (§14, §15, §17, §19)."""
import datetime
from collections import OrderedDict, defaultdict

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth

from apps.chart.models import CLASSES, Account
from apps.ledger.models import ZERO, Ecriture, LigneEcriture

from .cgnc_etats import BILAN_ACTIF, BILAN_PASSIF, CPC


def lignes_qs(company, date_debut=None, date_fin=None, fiscal_year=None, validees=False):
    qs = LigneEcriture.objects.filter(company=company)
    if fiscal_year is not None:
        qs = qs.filter(ecriture__fiscal_year=fiscal_year)
    if date_debut:
        qs = qs.filter(ecriture__date__gte=date_debut)
    if date_fin:
        qs = qs.filter(ecriture__date__lte=date_fin)
    if validees:
        qs = qs.filter(ecriture__statut=Ecriture.VALIDEE)
    return qs


# ---------------------------------------------------------------- Balance

def balance(company, *, fiscal_year, date_debut=None, date_fin=None, auxiliaire=False, classe=None,
            compte_debut=None, compte_fin=None, collectif=None, validees=False, sans_mouvement=False):
    qs = lignes_qs(company, date_debut, date_fin, fiscal_year, validees)
    key = "compte_auxiliaire" if auxiliaire else "compte"
    if auxiliaire:
        qs = qs.exclude(compte_auxiliaire=None)
        if collectif:
            qs = qs.filter(compte__type_collectif=collectif)
    if classe:
        qs = qs.filter(compte__classe=classe)
    if compte_debut:
        qs = qs.filter(**{f"{key}__numero__gte": compte_debut})
    if compte_fin:
        qs = qs.filter(**{f"{key}__numero__lte": compte_fin + "￿"})
    rows = (qs.values(f"{key}_id", f"{key}__numero", f"{key}__libelle", "compte__classe", "compte__numero")
            .annotate(d=Sum("debit"), c=Sum("credit")).order_by(f"{key}__numero"))
    rows = list(rows)
    if sans_mouvement:
        # Comptes du plan sans écriture sur la période : affichés à zéro (§ remarques de test)
        seen = {r[f"{key}_id"] for r in rows}
        accs = Account.objects.filter(company=company, est_actif=True,
                                      type_compte=Account.AUXILIAIRE if auxiliaire else Account.GENERAL)
        if auxiliaire and collectif:
            accs = accs.filter(compte_collectif__type_collectif=collectif)
        if classe:
            accs = accs.filter(classe=classe)
        if compte_debut:
            accs = accs.filter(numero__gte=compte_debut)
        if compte_fin:
            accs = accs.filter(numero__lte=compte_fin + "\uffff")
        for a in accs.select_related("compte_collectif"):
            if a.id not in seen:
                rows.append({f"{key}_id": a.id, f"{key}__numero": a.numero, f"{key}__libelle": a.libelle,
                             "compte__classe": a.classe,
                             "compte__numero": a.compte_collectif.numero if auxiliaire and a.compte_collectif else a.numero,
                             "d": ZERO, "c": ZERO})
        rows.sort(key=lambda r: r[f"{key}__numero"])
    lignes, totaux = [], {"debit": ZERO, "credit": ZERO, "solde_debiteur": ZERO, "solde_crediteur": ZERO}
    sous_totaux = OrderedDict()
    for r in rows:
        d, c = r["d"] or ZERO, r["c"] or ZERO
        solde = d - c
        row = {
            "compte_id": r[f"{key}_id"], "numero": r[f"{key}__numero"], "libelle": r[f"{key}__libelle"],
            "classe": r["compte__classe"], "collectif": r["compte__numero"] if auxiliaire else None,
            "debit": d, "credit": c,
            "solde_debiteur": solde if solde > 0 else ZERO, "solde_crediteur": -solde if solde < 0 else ZERO,
        }
        lignes.append(row)
        for k in totaux:
            totaux[k] += row[k]
        if not auxiliaire:
            st = sous_totaux.setdefault(row["classe"], {"classe": row["classe"], "libelle": CLASSES.get(row["classe"], ""),
                                                         "debit": ZERO, "credit": ZERO, "solde_debiteur": ZERO,
                                                         "solde_crediteur": ZERO})
            for k in ("debit", "credit", "solde_debiteur", "solde_crediteur"):
                st[k] += row[k]
    return {
        "lignes": lignes, "totaux": totaux, "classes": list(sous_totaux.values()),
        "equilibree": totaux["debit"] == totaux["credit"] and totaux["solde_debiteur"] == totaux["solde_crediteur"],
    }


# ---------------------------------------------------------------- Grand livre

def grand_livre(company, *, fiscal_year, date_debut=None, date_fin=None, auxiliaire=False, compte_debut=None,
                compte_fin=None, classe=None, validees=False, limit=20000):
    key = "compte_auxiliaire" if auxiliaire else "compte"
    base = lignes_qs(company, None, date_fin, fiscal_year, validees)
    if auxiliaire:
        base = base.exclude(compte_auxiliaire=None)
    if classe:
        base = base.filter(compte__classe=classe)
    if compte_debut:
        base = base.filter(**{f"{key}__numero__gte": compte_debut})
    if compte_fin:
        base = base.filter(**{f"{key}__numero__lte": compte_fin + "￿"})
    reports = {}
    if date_debut and date_debut > fiscal_year.date_debut:
        for r in base.filter(ecriture__date__lt=date_debut).values(f"{key}_id").annotate(d=Sum("debit"), c=Sum("credit")):
            reports[r[f"{key}_id"]] = (r["d"] or ZERO, r["c"] or ZERO)
        base = base.filter(ecriture__date__gte=date_debut)
    qs = (base.select_related("ecriture__journal", "compte", "compte_auxiliaire")
          .order_by(f"{key}__numero", "ecriture__date", "ecriture__journal__code", "ecriture__numero_piece", "id"))
    comptes = OrderedDict()
    for l in qs[:limit]:
        acc = l.compte_auxiliaire if auxiliaire else l.compte
        g = comptes.get(acc.id)
        if g is None:
            rd, rc = reports.pop(acc.id, (ZERO, ZERO))
            g = comptes[acc.id] = {"compte_id": acc.id, "numero": acc.numero, "libelle": acc.libelle,
                                   "report_debit": rd, "report_credit": rc, "lignes": [],
                                   "total_debit": rd, "total_credit": rc, "_solde": rd - rc}
        g["_solde"] += l.debit - l.credit
        g["total_debit"] += l.debit
        g["total_credit"] += l.credit
        g["lignes"].append({
            "ecriture_id": l.ecriture_id, "date": l.ecriture.date, "journal": l.ecriture.journal.code,
            "piece": l.ecriture.numero_piece, "libelle": l.libelle or l.ecriture.libelle,
            "contrepartie": l.compte.numero if auxiliaire else (l.compte_auxiliaire.numero if l.compte_auxiliaire else ""),
            "debit": l.debit, "credit": l.credit, "solde": g["_solde"], "lettrage": l.lettrage,
            "statut": l.ecriture.statut,
        })
    # comptes sans mouvement sur la période mais avec un report
    for acc_id, (rd, rc) in reports.items():
        if rd == rc:
            continue
        acc = Account.objects.get(pk=acc_id)
        comptes[acc_id] = {"compte_id": acc_id, "numero": acc.numero, "libelle": acc.libelle, "report_debit": rd,
                           "report_credit": rc, "lignes": [], "total_debit": rd, "total_credit": rc, "_solde": rd - rc}
    out = sorted(comptes.values(), key=lambda g: g["numero"])
    for g in out:
        s = g.pop("_solde")
        g["solde_final"] = s
    return {"comptes": out, "tronque": qs.count() > limit}


# ---------------------------------------------------------------- Bilan / CPC

def soldes_par_compte(company, fiscal_year, date_fin=None, validees=False):
    qs = lignes_qs(company, None, date_fin, fiscal_year, validees)
    return {r["compte__numero"]: (r["d"] or ZERO) - (r["c"] or ZERO)
            for r in qs.values("compte__numero").annotate(d=Sum("debit"), c=Sum("credit"))}


def _match(numero, prefixes):
    best = -1
    for p in prefixes:
        if p != "RESULTAT" and numero.startswith(p):
            best = max(best, len(p))
    return best


def _affecter(soldes, postes):
    """Affecte chaque compte au poste de préfixe le plus long. postes: {cle: [prefixes]}."""
    out = defaultdict(lambda: ZERO)
    detail = defaultdict(list)
    non_affectes = {}
    for numero, solde in soldes.items():
        best, cle = -1, None
        for k, prefixes in postes.items():
            m = _match(numero, prefixes)
            if m > best:
                best, cle = m, k
        if cle is None:
            non_affectes[numero] = solde
        else:
            out[cle] += solde
            detail[cle].append(numero)
    return out, detail, non_affectes


def cpc(company, fiscal_year, date_fin=None, validees=False):
    soldes = {n: s for n, s in soldes_par_compte(company, fiscal_year, date_fin, validees).items() if n[0] in "678"}
    postes = {(i, j): prefixes for i, (_, _, _, items) in enumerate(CPC) for j, (_, prefixes) in enumerate(items)}
    montants, _, non_affectes = _affecter(soldes, postes)
    sections = OrderedDict()
    for i, (code, libelle, sens, items) in enumerate(CPC):
        lignes = []
        for j, (lib, _) in enumerate(items):
            v = montants.get((i, j), ZERO)
            v = -v if sens == "P" else v  # produits : crédit − débit
            lignes.append({"libelle": lib, "montant": v})
        sections[code] = {"code": code, "libelle": libelle, "sens": sens, "lignes": lignes,
                          "total": sum((l["montant"] for l in lignes), ZERO)}
    t = {k: sections[k]["total"] for k in sections}
    r_expl = t["I"] - t["II"]
    r_fin = t["IV"] - t["V"]
    r_courant = r_expl + r_fin
    r_nc = t["VIII"] - t["IX"]
    r_avant = r_courant + r_nc
    r_net = r_avant - t["XII"]
    autres = sum((-s if n[0] in "78" else s for n, s in non_affectes.items()), ZERO)
    return {
        "sections": list(sections.values()),
        "resultats": [
            {"code": "III", "libelle": "RÉSULTAT D'EXPLOITATION (I − II)", "montant": r_expl, "apres": "II"},
            {"code": "VI", "libelle": "RÉSULTAT FINANCIER (IV − V)", "montant": r_fin, "apres": "V"},
            {"code": "VII", "libelle": "RÉSULTAT COURANT (III + VI)", "montant": r_courant, "apres": "V"},
            {"code": "X", "libelle": "RÉSULTAT NON COURANT (VIII − IX)", "montant": r_nc, "apres": "IX"},
            {"code": "XI", "libelle": "RÉSULTAT AVANT IMPÔTS (VII + X)", "montant": r_avant, "apres": "IX"},
            {"code": "XIII", "libelle": "RÉSULTAT NET (XI − XII)", "montant": r_net, "apres": "XII"},
        ],
        "resultat_net": r_net,
        "total_produits": t["I"] + t["IV"] + t["VIII"],
        "total_charges": t["II"] + t["V"] + t["IX"] + t["XII"],
        "non_affectes": [{"numero": n, "solde": s} for n, s in sorted(non_affectes.items())],
        "ecart_non_affectes": autres,
    }


def bilan(company, fiscal_year, date_fin=None, validees=False):
    soldes = soldes_par_compte(company, fiscal_year, date_fin, validees)
    resultat = cpc(company, fiscal_year, date_fin, validees)["resultat_net"]
    bilan_soldes = {n: s for n, s in soldes.items() if n[0] in "12345"}

    postes = {}
    for gi, (_, items) in enumerate(BILAN_ACTIF):
        for pi, (_, _, brut, amort) in enumerate(items):
            postes[("A", gi, pi, "brut")] = brut
            if amort:
                postes[("A", gi, pi, "amort")] = amort
    for gi, (_, items) in enumerate(BILAN_PASSIF):
        for pi, (_, _, prefixes) in enumerate(items):
            postes[("P", gi, pi)] = prefixes
    montants, detail, non_affectes = _affecter(bilan_soldes, postes)

    actif, total_actif = [], {"brut": ZERO, "amort": ZERO, "net": ZERO}
    for gi, (titre, items) in enumerate(BILAN_ACTIF):
        lignes, st = [], {"brut": ZERO, "amort": ZERO, "net": ZERO}
        for pi, (code, lib, _, amort) in enumerate(items):
            brut = montants.get(("A", gi, pi, "brut"), ZERO)
            am = -montants.get(("A", gi, pi, "amort"), ZERO)
            lignes.append({"code": code, "libelle": lib, "brut": brut, "amort": am, "net": brut - am})
            st["brut"] += brut
            st["amort"] += am
            st["net"] += brut - am
        for k in st:
            total_actif[k] += st[k]
        actif.append({"titre": titre, "lignes": lignes, "total": st})

    passif, total_passif = [], ZERO
    for gi, (titre, items) in enumerate(BILAN_PASSIF):
        lignes, st = [], ZERO
        for pi, (code, lib, prefixes) in enumerate(items):
            v = -montants.get(("P", gi, pi), ZERO)
            if "RESULTAT" in prefixes:
                v += resultat
            lignes.append({"code": code, "libelle": lib, "montant": v})
            st += v
        total_passif += st
        passif.append({"titre": titre, "lignes": lignes, "total": st})

    ecart = total_actif["net"] - total_passif
    return {
        "actif": actif, "passif": passif, "total_actif": total_actif, "total_passif": total_passif,
        "resultat_net": resultat, "equilibre": ecart == 0, "ecart": ecart,
        "non_affectes": [{"numero": n, "solde": s} for n, s in sorted(non_affectes.items())],
    }


def previous_year(fiscal_year):
    from apps.fiscal.models import FiscalYear
    return (FiscalYear.objects.filter(company=fiscal_year.company, date_fin__lt=fiscal_year.date_debut)
            .order_by("-date_fin").first())


# ---------------------------------------------------------------- Indicateurs (accueil)

def _sum(qs, prefixes, sens):
    q = Q()
    for p in prefixes:
        q |= Q(compte__numero__startswith=p)
    t = qs.filter(q).aggregate(d=Sum("debit"), c=Sum("credit"))
    d, c = t["d"] or ZERO, t["c"] or ZERO
    return d - c if sens == "D" else c - d


def indicateurs(company, fiscal_year, date_debut=None, date_fin=None):
    periode = lignes_qs(company, date_debut, date_fin, fiscal_year)
    cumul = lignes_qs(company, None, date_fin, fiscal_year)  # soldes de bilan à la date de fin
    produits = _sum(periode, ["7"], "C")
    charges = _sum(periode, ["6"], "D")
    tva = _sum(cumul, ["4455"], "C") - _sum(cumul, ["3455"], "D")
    mensuel = OrderedDict()
    for r in (lignes_qs(company, None, None, fiscal_year)
              .filter(Q(compte__classe="6") | Q(compte__classe="7"))
              .annotate(m=TruncMonth("ecriture__date")).values("m", "compte__classe")
              .annotate(d=Sum("debit"), c=Sum("credit")).order_by("m")):
        key = r["m"].strftime("%Y-%m")
        m = mensuel.setdefault(key, {"mois": key, "produits": ZERO, "charges": ZERO})
        if r["compte__classe"] == "7":
            m["produits"] += (r["c"] or ZERO) - (r["d"] or ZERO)
        else:
            m["charges"] += (r["d"] or ZERO) - (r["c"] or ZERO)
    repartition = []
    for r in (periode.filter(compte__classe="6").values("compte__numero")
              .annotate(d=Sum("debit"), c=Sum("credit"))):
        repartition.append((r["compte__numero"][:3], (r["d"] or ZERO) - (r["c"] or ZERO)))
    groupes = defaultdict(lambda: ZERO)
    for k, v in repartition:
        groupes[k] += v
    return {
        "chiffre_affaires": _sum(periode, ["711", "712"], "C"),
        "achats": _sum(periode, ["611", "612"], "D"),
        "produits": produits, "charges": charges, "resultat": produits - charges,
        "banques": _sum(cumul, ["514", "554"], "D"),
        "caisse": _sum(cumul, ["516"], "D"),
        "creances_clients": _sum(cumul, ["342"], "D"),
        "dettes_fournisseurs": _sum(cumul, ["441"], "C"),
        "tva": tva,
        "brouillards": Ecriture.objects.filter(company=company, fiscal_year=fiscal_year,
                                               statut=Ecriture.BROUILLARD).count(),
        "nb_ecritures": Ecriture.objects.filter(company=company, fiscal_year=fiscal_year).count(),
        "mensuel": list(mensuel.values()),
        "repartition_charges": sorted(({"poste": k, "montant": v} for k, v in groupes.items() if v),
                                      key=lambda x: -x["montant"])[:6],
    }
