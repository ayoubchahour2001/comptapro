"""
Liasse fiscale / états de synthèse — modèle normal (CGNC) : bilan, CPC, ESG, tableau de
financement et tous les tableaux de l'ETIC (A1 à A3, B1 à B14, C1 à C5).

⚠ À faire valider par un expert-comptable (§17, §32). La numérotation « Tableau n° » est
interne à l'application ; la correspondance avec le modèle de la DGI en vigueur est à vérifier.

Chaque tableau est :
  - « auto »   : calculé entièrement depuis la comptabilité ;
  - « manuel » : informations hors comptabilité saisies dans l'application (sûretés, capital…) ;
  - « mixte »  : calculé, complété par des lignes saisies (réintégrations fiscales…).

Format d'un tableau :
  {code, numero, ref, titre, mode, note, colonnes: [{label, type}],
   lignes: [{c: [cellules], s: style} | {bloc: clé}],
   blocs: {clé: {titre, colonnes, types, lignes: [[...]]}}}
Styles : "section" (bandeau), "sub" (sous-total), "total", "" (ligne normale).
"""
from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from django.db.models import Q, Sum

from apps.chart.models import Account, ReferenceAccount
from apps.fiscal.models import FiscalYear
from apps.ledger.models import ZERO, Ecriture, LigneEcriture

from . import services
from .cgnc_etats import CPC
from .models import LiasseSaisie

M = "montant"
T = "texte"


def col(label, type_=M):
    return {"label": label, "type": type_}


def L(*cells, s="", v=None):
    """Ligne de tableau. s : style (section, sub, total) ; v : libellé vertical (colonne de gauche du modèle).
    Une cellule None est « sans objet » (grisée à l'édition)."""
    d = {"c": list(cells), "s": s}
    if v:
        d["v"] = v
    return d


def dec(v):
    if v in (None, ""):
        return ZERO
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v))
    s = str(v).replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    s = s.replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        return ZERO


class Ctx:
    def __init__(self, company, fy):
        self.company = company
        self.fy = fy
        self.prev = services.previous_year(fy)
        self.prev2 = services.previous_year(self.prev) if self.prev else None
        self.saisie = {s.code: s.data for s in LiasseSaisie.objects.filter(fiscal_year=fy)}
        self._ref = None
        self._cache = {}

    def ref_label(self, numero4):
        if self._ref is None:
            self._ref = dict(ReferenceAccount.objects.values_list("numero", "libelle"))
        return self._ref.get(numero4)

    # --- agrégats ----------------------------------------------------------------
    def qs(self, fy, prefixes, an=None):
        q = Q()
        for p in prefixes:
            q |= Q(compte__numero__startswith=p)
        qs = LigneEcriture.objects.filter(company=self.company, ecriture__fiscal_year=fy).filter(q)
        if an is True:
            qs = qs.filter(ecriture__source=Ecriture.ANOUVEAUX)
        elif an is False:
            qs = qs.exclude(ecriture__source=Ecriture.ANOUVEAUX)
        return qs

    def dc(self, fy, prefixes, an=None):
        if fy is None:
            return ZERO, ZERO
        key = (fy.id, tuple(prefixes), an)
        if key not in self._cache:
            t = self.qs(fy, prefixes, an).aggregate(d=Sum("debit"), c=Sum("credit"))
            self._cache[key] = (t["d"] or ZERO, t["c"] or ZERO)
        return self._cache[key]

    def solde_d(self, fy, prefixes, an=None):
        d, c = self.dc(fy, prefixes, an)
        return d - c

    def solde_c(self, fy, prefixes, an=None):
        d, c = self.dc(fy, prefixes, an)
        return c - d

    def par_compte4(self, fy, prefixes, an=None):
        """{numéro à 4 chiffres: (débit, crédit)} trié."""
        out = OrderedDict()
        if fy is None:
            return out
        rows = (self.qs(fy, prefixes, an).values("compte__numero").annotate(d=Sum("debit"), c=Sum("credit"))
                .order_by("compte__numero"))
        for r in rows:
            k = r["compte__numero"][:4]
            d0, c0 = out.get(k, (ZERO, ZERO))
            out[k] = (d0 + (r["d"] or ZERO), c0 + (r["c"] or ZERO))
        return out

    def label4(self, k):
        lab = self.ref_label(k)
        if lab:
            return lab
        a = Account.objects.filter(company=self.company, numero__startswith=k).order_by("numero").first()
        return a.libelle if a else k

    # --- saisie manuelle ----------------------------------------------------------
    def bloc(self, code, key, ncols, defaults=None):
        rows = (self.saisie.get(code) or {}).get(key)
        if rows is None:
            rows = defaults or []
        return [list(r) + [""] * (ncols - len(r)) for r in rows]


def bloc_total(rows, idx):
    return sum((dec(r[idx]) for r in rows), ZERO)


# =========================================================================== Identification

def t_identification(x):
    c = x.company
    lignes = [L(k, v or "") for k, v in [
        ("Raison sociale", c.raison_sociale), ("Forme juridique", c.forme_juridique), ("Activité", c.activite),
        ("Identifiant fiscal (IF)", c.identifiant_fiscal), ("Identifiant commun de l'entreprise (ICE)", c.ice),
        ("Registre de commerce (RC)", c.registre_commerce), ("Taxe professionnelle", c.taxe_professionnelle),
        ("N° CNSS", c.cnss), ("Adresse", " ".join(filter(None, [c.adresse, c.code_postal, c.ville]))),
        ("Capital social", services_fmt(c.capital) if c.capital else ""),
        ("Exercice", f"du {x.fy.date_debut:%d/%m/%Y} au {x.fy.date_fin:%d/%m/%Y}"),
        ("Devise", c.devise),
    ]]
    return {"code": "ID", "numero": 0, "ref": "Pièce annexe", "titre": "Identification de l'entreprise",
            "mode": "auto", "colonnes": [col("Rubrique", T), col("Information", T)], "lignes": lignes}


def services_fmt(v):
    from .rendu import fmt0
    return fmt0(v)


# =========================================================================== Bilan / CPC

# Modèle normal — Tableau n°1 : (libellé vertical, [(lettre, titre du poste, [(ligne, préfixes brut, préfixes amort.)])], titre du total)
ACTIF_DETAIL = [
    ("ACTIF IMMOBILISÉ", [
        ("A", "IMMOBILISATIONS EN NON-VALEURS", [
            ("Frais préliminaires", ["211"], ["2811"]),
            ("Charges à répartir sur plusieurs exercices", ["212"], ["2812"]),
            ("Primes de remboursement des obligations", ["213"], ["2813"]),
        ]),
        ("B", "IMMOBILISATIONS INCORPORELLES", [
            ("Immobilisations en recherche et développement", ["221"], ["2821", "2921"]),
            ("Brevets, marques, droits et valeurs similaires", ["222"], ["2822", "2922"]),
            ("Fonds commercial", ["223"], ["2823", "2923"]),
            ("Autres immobilisations incorporelles", ["228"], ["2828", "2928"]),
        ]),
        ("C", "IMMOBILISATIONS CORPORELLES", [
            ("Terrains", ["231"], ["2831", "2931"]),
            ("Constructions", ["232"], ["2832", "2932"]),
            ("Installations techniques, matériel et outillage", ["233"], ["2833", "2933"]),
            ("Matériel de transport", ["234"], ["2834", "2934"]),
            ("Mobilier, matériel de bureau et aménagements divers", ["235"], ["2835", "2935"]),
            ("Autres immobilisations corporelles", ["238"], ["2838", "2938"]),
            ("Immobilisations corporelles en cours", ["239"], ["2939"]),
        ]),
        ("D", "IMMOBILISATIONS FINANCIÈRES", [
            ("Prêts immobilisés", ["241"], ["2941"]),
            ("Autres créances financières", ["248"], ["2948"]),
            ("Titres de participation", ["251"], ["2951"]),
            ("Autres titres immobilisés", ["258"], ["2958"]),
        ]),
        ("E", "ÉCARTS DE CONVERSION – ACTIF", [
            ("Diminution des créances immobilisées", ["271"], None),
            ("Augmentation des dettes de financement", ["272"], None),
        ]),
    ], "TOTAL I (A+B+C+D+E)"),
    ("ACTIF CIRCULANT", [
        ("F", "STOCKS", [
            ("Marchandises", ["311"], ["3911"]),
            ("Matières et fournitures consommables", ["312"], ["3912"]),
            ("Produits en cours", ["313"], ["3913"]),
            ("Produits intermédiaires et produits résiduels", ["314"], ["3914"]),
            ("Produits finis", ["315"], ["3915"]),
        ]),
        ("G", "CRÉANCES DE L'ACTIF CIRCULANT", [
            ("Fournisseurs débiteurs, avances et acomptes", ["341"], ["3941"]),
            ("Clients et comptes rattachés", ["342"], ["3942"]),
            ("Personnel", ["343"], ["3943"]),
            ("État", ["345"], ["3945"]),
            ("Comptes d'associés", ["346"], ["3946"]),
            ("Autres débiteurs", ["348"], ["3948"]),
            ("Comptes de régularisation – Actif", ["349"], None),
        ]),
        ("H", "TITRES ET VALEURS DE PLACEMENT", None),
        ("I", "ÉCARTS DE CONVERSION – ACTIF (éléments circulants)", None),
    ], "TOTAL II (F+G+H+I)"),
    ("TRÉSORERIE", [
        ("", "TRÉSORERIE – ACTIF", [
            ("Chèques et valeurs à encaisser", ["511"], None),
            ("Banques, T.G. et C.C.P.", ["514", "515"], None),
            ("Caisses, régies d'avances et accréditifs", ["516", "517", "518"], None),
        ]),
    ], "TOTAL III"),
]

PASSIF_DETAIL = [
    ("FINANCEMENT PERMANENT", [
        ("A", "CAPITAUX PROPRES", "CP"),
        ("B", "CAPITAUX PROPRES ASSIMILÉS", [
            ("Subventions d'investissement", ["131"]),
            ("Provisions réglementées", ["135"]),
        ]),
        ("C", "DETTES DE FINANCEMENT", [
            ("Emprunts obligataires", ["141"]),
            ("Autres dettes de financement", ["148"]),
        ]),
        ("D", "PROVISIONS DURABLES POUR RISQUES ET CHARGES", [
            ("Provisions pour risques", ["151"]),
            ("Provisions pour charges", ["155"]),
        ]),
        ("", "COMPTES DE LIAISON DES ÉTABLISSEMENTS", None),
        ("E", "ÉCARTS DE CONVERSION – PASSIF", [
            ("Augmentation des créances immobilisées", ["171"]),
            ("Diminution des dettes de financement", ["172"]),
        ]),
    ], "TOTAL I (A+B+C+D+E)"),
    ("PASSIF CIRCULANT", [
        ("F", "DETTES DU PASSIF CIRCULANT", [
            ("Fournisseurs et comptes rattachés", ["441"]),
            ("Clients créditeurs, avances et acomptes", ["442"]),
            ("Personnel", ["443"]),
            ("Organismes sociaux", ["444"]),
            ("État", ["445"]),
            ("Comptes d'associés", ["446"]),
            ("Autres créanciers", ["448"]),
            ("Comptes de régularisation – Passif", ["449"]),
        ]),
        ("G", "AUTRES PROVISIONS POUR RISQUES ET CHARGES", None),
        ("H", "ÉCARTS DE CONVERSION – PASSIF (éléments circulants)", None),
    ], "TOTAL II (F+G+H)"),
    ("TRÉSORERIE", [
        ("", "TRÉSORERIE – PASSIF", [
            ("Crédits d'escompte", ["552"]),
            ("Crédits de trésorerie", ["553"]),
            ("Banques (soldes créditeurs)", ["554", "556"]),
        ]),
    ], "TOTAL III"),
]


def _repartir(valeurs, total):
    """Ajoute l'éventuel écart (comptes hors détail) à la dernière ligne pour que le détail = total du poste."""
    if valeurs and sum(valeurs, ZERO) != total:
        valeurs[-1] += total - sum(valeurs, ZERO)
    return valeurs


def _actif_valeurs(x, fy):
    """[(section, total, [(poste, total, [(ligne, brut, amort, net, amort_sans_objet)])])] pour un exercice."""
    if fy is None:
        return None
    b = services.bilan(x.company, fy)
    out, gi = [], 0
    for vtitre, postes, _ in ACTIF_DETAIL:
        st = {"brut": ZERO, "amort": ZERO, "net": ZERO}
        res = []
        for pi, (code, titre, lignes) in enumerate(postes):  # totaux des postes : ceux du bilan (référence)
            ref = b["actif"][gi]["lignes"][pi]
            det = []
            if lignes:
                br = _repartir([x.solde_d(fy, l[1]) for l in lignes], ref["brut"])
                am = _repartir([x.solde_c(fy, l[2]) if l[2] else ZERO for l in lignes], ref["amort"])
                for l, vb, va in zip(lignes, br, am):
                    det.append((l[0], vb, va, vb - va, l[2] is None and va == 0))
            res.append((code, titre, ref, det))
            for k in st:
                st[k] += ref[k]
        out.append((vtitre, st, res))
        gi += 1
    return out, b


def t_bilan_actif(x):
    cur, b = _actif_valeurs(x, x.fy)
    prev = _actif_valeurs(x, x.prev)
    pv = prev[0] if prev else None
    lignes = []
    for si, (vtitre, st, postes) in enumerate(cur):
        for pi, (code, titre, ref, det) in enumerate(postes):
            n1 = pv[si][2][pi][2]["net"] if pv else ZERO
            # amortissements « sans objet » (cellule grisée) : écarts de conversion, trésorerie
            grey = (all(d[4] for d in det) if det else code == "I") and ref["amort"] == 0
            lignes.append(L(code, titre + (f" ({code})" if code else ""), ref["brut"], None if grey else ref["amort"],
                            ref["net"], n1, s="sub", v=vtitre))
            for di, (lab, vb, va, vn, sans) in enumerate(det):
                n1d = pv[si][2][pi][3][di][3] if pv and pv[si][2][pi][3] else ZERO
                lignes.append(L("", lab, vb, None if sans else va, vn, n1d, v=vtitre))
        tn1 = pv[si][1]["net"] if pv else ZERO
        lignes.append(L("", ACTIF_DETAIL[si][2], st["brut"], st["amort"], st["net"], tn1, s="total", v=vtitre))
    ta = b["total_actif"]
    lignes.append(L("", "TOTAL GÉNÉRAL (I+II+III)", ta["brut"], ta["amort"], ta["net"],
                    pv and sum((s_[1]["net"] for s_ in pv), ZERO) or ZERO, s="total"))
    return {"code": "T1", "numero": 1, "ref": "Bilan (actif)", "titre": "Bilan (actif)", "mode": "auto",
            "colonnes": [col("Réf.", T), col("ACTIF", T), col("Brut"), col("Amortissements et provisions"),
                         col(f"Net exercice {x.fy.code}"), col(f"Net exercice précédent{' ' + x.prev.code if x.prev else ''}")],
            "lignes": lignes, "controle": {"equilibre": b["equilibre"], "ecart": b["ecart"]}}


def _passif_valeurs(x, fy):
    if fy is None:
        return None
    b = services.bilan(x.company, fy)
    out = []
    # postes du bilan (services) dans l'ordre : groupe 0 = A1..A8,B,C,D,L,E ; 1 = F,G,H ; 2 = I
    g0 = b["passif"][0]["lignes"]
    refs = {
        (0, "A"): sum((l["montant"] for l in g0[:8]), ZERO), (0, "B"): g0[8]["montant"], (0, "C"): g0[9]["montant"],
        (0, "D"): g0[10]["montant"], (0, ""): g0[11]["montant"], (0, "E"): g0[12]["montant"],
        (1, "F"): b["passif"][1]["lignes"][0]["montant"], (1, "G"): b["passif"][1]["lignes"][1]["montant"],
        (1, "H"): b["passif"][1]["lignes"][2]["montant"], (2, ""): b["passif"][2]["lignes"][0]["montant"],
    }
    for si, (vtitre, postes, _) in enumerate(PASSIF_DETAIL):
        res, st = [], ZERO
        for code, titre, lignes in postes:
            tot = refs[(si, code)]
            det = []
            if lignes == "CP":
                capital = g0[0]["montant"]
                non_appele = x.solde_c(fy, ["1119"])
                det = [("Capital social ou personnel (1)", capital - non_appele),
                       ("moins : Actionnaires, capital souscrit non appelé", non_appele),
                       ("Prime d'émission, de fusion, d'apport", g0[1]["montant"]),
                       ("Écarts de réévaluation", g0[2]["montant"]),
                       ("Réserve légale", g0[3]["montant"]),
                       ("Autres réserves", g0[4]["montant"]),
                       ("Report à nouveau (2)", g0[5]["montant"]),
                       ("Résultats nets en instance d'affectation (2)", g0[6]["montant"]),
                       ("Résultat net de l'exercice (2)", g0[7]["montant"])]
            elif lignes:
                vals = _repartir([x.solde_c(fy, l[1]) for l in lignes], tot)
                det = [(l[0], v) for l, v in zip(lignes, vals)]
            res.append((code, titre, tot, det))
            st += tot
        out.append((vtitre, st, res))
    return out, b


def t_bilan_passif(x):
    cur, b = _passif_valeurs(x, x.fy)
    prev = _passif_valeurs(x, x.prev)
    pv = prev[0] if prev else None
    lignes = []
    for si, (vtitre, st, postes) in enumerate(cur):
        for pi, (code, titre, tot, det) in enumerate(postes):
            n1 = pv[si][2][pi][2] if pv else ZERO
            lab = "Total des capitaux propres (A)" if code == "A" else titre + (f" ({code})" if code else "")
            if code == "A":
                lignes.append(L("", "CAPITAUX PROPRES", "", "", s="section", v=vtitre))
                for di, (l, v) in enumerate(det):
                    lignes.append(L("", l, v, pv[si][2][pi][3][di][1] if pv else ZERO, v=vtitre))
                lignes.append(L("A", lab, tot, n1, s="sub", v=vtitre))
                continue
            lignes.append(L(code, lab, tot, n1, s="sub", v=vtitre))
            for di, (l, v) in enumerate(det):
                lignes.append(L("", l, v, pv[si][2][pi][3][di][1] if pv else ZERO, v=vtitre))
        lignes.append(L("", PASSIF_DETAIL[si][2], st, pv[si][1] if pv else ZERO, s="total", v=vtitre))
    lignes.append(L("", "TOTAL GÉNÉRAL (I+II+III)", b["total_passif"],
                    pv and sum((s_[1] for s_ in pv), ZERO) or ZERO, s="total"))
    return {"code": "T2", "numero": 2, "ref": "Bilan (passif)", "titre": "Bilan (passif)", "mode": "auto",
            "colonnes": [col("Réf.", T), col("PASSIF", T), col(f"Exercice {x.fy.code}"),
                         col(f"Exercice précédent{' ' + x.prev.code if x.prev else ''}")],
            "lignes": lignes,
            "note": "(1) Capital personnel débiteur. (2) Bénéficiaire (+) ; déficitaire (−)."}


def t_cpc(x):
    c = services.cpc(x.company, x.fy)
    p = services.cpc(x.company, x.prev) if x.prev else None
    res_after = {}
    for i, r in enumerate(c["resultats"]):
        res_after.setdefault(r["apres"], []).append((i, r))
    VERT = {"I": "EXPLOITATION", "II": "EXPLOITATION", "III": "EXPLOITATION", "IV": "FINANCIER", "V": "FINANCIER",
            "VI": "FINANCIER", "VIII": "NON COURANT", "IX": "NON COURANT", "X": "NON COURANT"}
    lignes = []
    for si, s in enumerate(c["sections"]):
        v = VERT.get(s["code"])
        lignes.append(L(s["code"], s["libelle"], "", "", "", "", s="section", v=v))
        for li, l in enumerate(s["lignes"]):
            n1 = p["sections"][si]["lignes"][li]["montant"] if p else ZERO
            lignes.append(L("", l["libelle"], l["montant"], ZERO, l["montant"], n1, v=v))
            if s["code"] == "I" and li == 1:  # chiffre d'affaires = ventes de marchandises + biens et services
                ca = s["lignes"][0]["montant"] + s["lignes"][1]["montant"]
                ca1 = (p["sections"][si]["lignes"][0]["montant"] + p["sections"][si]["lignes"][1]["montant"]) if p else ZERO
                lignes.append(L("", "Chiffre d'affaires", ca, ZERO, ca, ca1, s="sub", v=v))
        lignes.append(L("", f"TOTAL {s['code']}", s["total"], ZERO, s["total"], p["sections"][si]["total"] if p else ZERO,
                        s="sub", v=v))
        for i, r in res_after.get(s["code"], []):
            n1 = p["resultats"][i]["montant"] if p else ZERO
            lignes.append(L(r["code"], r["libelle"], r["montant"], ZERO, r["montant"], n1,
                            s="total", v=VERT.get(r["code"])))
    return {"code": "T3", "numero": 3, "ref": "CPC", "titre": "Compte de produits et charges (hors taxes)", "mode": "auto",
            "colonnes": [col("Réf.", T), col("Désignation", T), col("Propres à l'exercice (1)"),
                         col("Concernant les exercices précédents (2)"), col(f"Totaux de l'exercice (3 = 1 + 2)"),
                         col(f"Totaux de l'exercice précédent (4)")],
            "lignes": lignes,
            "note": "La colonne (2) « opérations concernant les exercices précédents » n'est pas distinguée en saisie : elle est à zéro."}


# =========================================================================== ESG

def esg_values(x, fy):
    if fy is None:
        return None
    sc = lambda *p: x.solde_c(fy, list(p))  # noqa: E731
    sd = lambda *p: x.solde_d(fy, list(p))  # noqa: E731
    c = services.cpc(x.company, fy)
    r = {k["code"]: k["montant"] for k in c["resultats"]}
    v = OrderedDict()
    v["1"] = sc("711")
    v["2"] = sd("611")
    v["I"] = v["1"] - v["2"]
    v["3"], v["4"], v["5"] = sc("712"), sc("713"), sc("714")
    v["II"] = v["3"] + v["4"] + v["5"]
    v["6"], v["7"] = sd("612"), sd("613", "614")
    v["III"] = v["6"] + v["7"]
    v["IV"] = v["I"] + v["II"] - v["III"]
    v["8"], v["9"], v["10"] = sc("716"), sd("616"), sd("617")
    v["V"] = v["IV"] + v["8"] - v["9"] - v["10"]
    v["11"], v["12"], v["13"], v["14"] = sc("718"), sd("618"), sc("719"), sd("619")
    v["VI"] = v["V"] + v["11"] - v["12"] + v["13"] - v["14"]
    v["VII"] = r["VI"]
    v["VIII"] = v["VI"] + v["VII"]
    v["IX"] = r["X"]
    v["15"] = sd("67")
    v["X"] = v["VIII"] + v["IX"] - v["15"]
    # CAF
    v["c1"] = v["X"]
    v["c2"] = sd("6191", "6192", "6193", "6195")
    v["c3"] = sd("6392", "6393")
    v["c4"] = sd("6591", "6594", "6595")
    v["c5"] = sc("7195")
    v["c6"] = sc("7392", "7393")
    v["c7"] = sc("757", "7594", "7595")
    v["c8"] = sc("751")
    v["c9"] = sd("651")
    v["CAF"] = v["c1"] + v["c2"] + v["c3"] + v["c4"] - v["c5"] - v["c6"] - v["c7"] - v["c8"] + v["c9"]
    v["c10"] = x.dc(fy, ["4464"], an=False)[1]
    v["AUTO"] = v["CAF"] - v["c10"]
    return v


def t_esg(x):
    n, p = esg_values(x, x.fy), esg_values(x, x.prev)
    g = lambda k: (n[k], p[k] if p else ZERO)  # noqa: E731
    rows = [
        ("section", "", "I. TABLEAU DE FORMATION DES RÉSULTATS (T.F.R.)", None),
        ("", "1", "Ventes de marchandises (en l'état)", "1"),
        ("", "2", "− Achats revendus de marchandises", "2"),
        ("sub", "I", "= MARGE BRUTE SUR VENTES EN L'ÉTAT", "I"),
        ("sub", "II", "+ PRODUCTION DE L'EXERCICE (3 + 4 + 5)", "II"),
        ("", "3", "Ventes de biens et services produits", "3"),
        ("", "4", "Variation de stocks de produits", "4"),
        ("", "5", "Immobilisations produites par l'entreprise pour elle-même", "5"),
        ("sub", "III", "− CONSOMMATION DE L'EXERCICE (6 + 7)", "III"),
        ("", "6", "Achats consommés de matières et fournitures", "6"),
        ("", "7", "Autres charges externes", "7"),
        ("sub", "IV", "= VALEUR AJOUTÉE (I + II − III)", "IV"),
        ("", "8", "+ Subventions d'exploitation", "8"),
        ("", "9", "− Impôts et taxes", "9"),
        ("", "10", "− Charges de personnel", "10"),
        ("sub", "V", "= EXCÉDENT BRUT D'EXPLOITATION (EBE) ou INSUFFISANCE (IBE)", "V"),
        ("", "11", "+ Autres produits d'exploitation", "11"),
        ("", "12", "− Autres charges d'exploitation", "12"),
        ("", "13", "+ Reprises d'exploitation, transferts de charges", "13"),
        ("", "14", "− Dotations d'exploitation", "14"),
        ("sub", "VI", "= RÉSULTAT D'EXPLOITATION (+ ou −)", "VI"),
        ("sub", "VII", "± RÉSULTAT FINANCIER", "VII"),
        ("sub", "VIII", "= RÉSULTAT COURANT (+ ou −)", "VIII"),
        ("sub", "IX", "± RÉSULTAT NON COURANT", "IX"),
        ("", "15", "− Impôts sur les résultats", "15"),
        ("total", "X", "= RÉSULTAT NET DE L'EXERCICE (+ ou −)", "X"),
        ("section", "", "II. CAPACITÉ D'AUTOFINANCEMENT (C.A.F.) — AUTOFINANCEMENT", None),
        ("", "1", "Résultat net de l'exercice (bénéfice + ; perte −)", "c1"),
        ("", "2", "+ Dotations d'exploitation (hors actif circulant et trésorerie)", "c2"),
        ("", "3", "+ Dotations financières (hors actif circulant et trésorerie)", "c3"),
        ("", "4", "+ Dotations non courantes (hors actif circulant et trésorerie)", "c4"),
        ("", "5", "− Reprises d'exploitation", "c5"),
        ("", "6", "− Reprises financières", "c6"),
        ("", "7", "− Reprises non courantes (y compris reprises sur subventions d'investissement)", "c7"),
        ("", "8", "− Produits des cessions d'immobilisations", "c8"),
        ("", "9", "+ Valeurs nettes d'amortissements des immobilisations cédées", "c9"),
        ("sub", "I", "CAPACITÉ D'AUTOFINANCEMENT (C.A.F.)", "CAF"),
        ("", "10", "− Distributions de bénéfices", "c10"),
        ("total", "II", "AUTOFINANCEMENT", "AUTO"),
    ]
    lignes = [L(ref, lab, *(g(k) if k else ("", "")), s=st) for st, ref, lab, k in rows]
    return {"code": "T4", "numero": 4, "ref": "ESG", "titre": "État des soldes de gestion (E.S.G.)", "mode": "auto",
            "colonnes": [col("Réf.", T), col("Désignation", T), col(f"Exercice {x.fy.code}"),
                         col(f"Exercice précédent{' ' + x.prev.code if x.prev else ''}")],
            "lignes": lignes}


# =========================================================================== Tableau de financement

def masses(x, fy):
    if fy is None:
        return None
    b = services.bilan(x.company, fy)
    fp = b["passif"][0]["total"]
    ai = b["actif"][0]["total"]["net"]
    ac = b["actif"][1]["total"]["net"]
    pc = b["passif"][1]["total"]
    ta = b["actif"][2]["total"]["net"]
    tp = b["passif"][2]["total"]
    return {"fp": fp, "ai": ai, "fr": fp - ai, "ac": ac, "pc": pc, "bfg": ac - pc, "tn": ta - tp}


def flux(x, fy):
    if fy is None:
        return None
    mv = lambda p: x.dc(fy, p, an=False)  # noqa: E731
    e = esg_values(x, fy)
    f = OrderedDict()
    f["caf"] = e["CAF"]
    f["distrib"] = e["c10"]
    f["A"] = f["caf"] - f["distrib"]
    f["ces_inc"] = x.solde_c(fy, ["7511"])
    f["ces_corp"] = x.solde_c(fy, ["7512"])
    f["ces_fin"] = x.solde_c(fy, ["7513"])
    f["recup"] = mv(["241", "248"])[1]
    f["B"] = f["ces_inc"] + f["ces_corp"] + f["ces_fin"] + f["recup"]
    f["aug_cap"] = mv(["111", "112", "113"])[1]
    f["subv"] = mv(["131"])[1]
    f["C"] = f["aug_cap"] + f["subv"]
    f["D"] = mv(["14"])[1]
    f["TOTAL_I"] = f["A"] + f["B"] + f["C"] + f["D"]
    f["acq_inc"] = mv(["22"])[0]
    f["acq_corp"] = mv(["23"])[0]
    f["acq_fin"] = mv(["25"])[0]
    f["aug_crea"] = mv(["24"])[0]
    f["E"] = f["acq_inc"] + f["acq_corp"] + f["acq_fin"] + f["aug_crea"]
    f["F"] = mv(["111"])[0]
    f["G"] = mv(["14"])[0]
    f["H"] = mv(["21"])[0]
    f["TOTAL_II"] = f["E"] + f["F"] + f["G"] + f["H"]
    return f


def t_financement(x):
    mn, mp = masses(x, x.fy), masses(x, x.prev) or {k: ZERO for k in ("fp", "ai", "fr", "ac", "pc", "bfg", "tn")}
    lignes = [L("", "I. SYNTHÈSE DES MASSES DU BILAN", "", "", "", "", s="section")]
    spec = [("1", "Financement permanent", "fp", "res"), ("2", "Moins actif immobilisé", "ai", "emp"),
            ("3", "= FONDS DE ROULEMENT FONCTIONNEL (1 − 2) (A)", "fr", None),
            ("4", "Actif circulant", "ac", "emp"), ("5", "Moins passif circulant", "pc", "res"),
            ("6", "= BESOIN DE FINANCEMENT GLOBAL (4 − 5) (B)", "bfg", None),
            ("7", "TRÉSORERIE NETTE (actif − passif) = A − B", "tn", None)]
    for ref, lab, k, sens in spec:
        var = mn[k] - mp[k]
        emp = res = ""
        if sens == "emp":
            emp, res = (var, ZERO) if var >= 0 else (ZERO, -var)
        elif sens == "res":
            emp, res = (ZERO, var) if var >= 0 else (-var, ZERO)
        lignes.append(L(ref, lab, mn[k], mp[k], emp, res, s="sub" if sens is None else ""))
    fn, fp_ = flux(x, x.fy), flux(x, x.prev)
    g = lambda k: (fp_[k] if fp_ else ZERO)  # noqa: E731
    lignes.append(L("", "II. EMPLOIS ET RESSOURCES", f"Ressources {x.fy.code}", f"Emplois {x.fy.code}",
                    f"Ressources {x.prev.code if x.prev else 'N−1'}", f"Emplois {x.prev.code if x.prev else 'N−1'}", s="section"))
    R = lambda ref, lab, k, s="": L(ref, lab, fn[k], "", g(k), "", s=s)  # noqa: E731
    E = lambda ref, lab, k, s="": L(ref, lab, "", fn[k], "", g(k), s=s)  # noqa: E731
    lignes += [
        L("I", "RESSOURCES STABLES DE L'EXERCICE (FLUX)", "", "", "", "", s="section"),
        R("", "AUTOFINANCEMENT (A)", "A", "sub"), R("", "Capacité d'autofinancement", "caf"),
        L("", "− Distributions de bénéfices", -fn["distrib"], "", -g("distrib"), ""),
        R("", "CESSIONS ET RÉDUCTIONS D'IMMOBILISATIONS (B)", "B", "sub"),
        R("", "Cessions d'immobilisations incorporelles", "ces_inc"), R("", "Cessions d'immobilisations corporelles", "ces_corp"),
        R("", "Cessions d'immobilisations financières", "ces_fin"), R("", "Récupérations sur créances immobilisées", "recup"),
        R("", "AUGMENTATION DES CAPITAUX PROPRES ET ASSIMILÉS (C)", "C", "sub"),
        R("", "Augmentation de capital, apports", "aug_cap"), R("", "Subventions d'investissement", "subv"),
        R("", "AUGMENTATION DES DETTES DE FINANCEMENT (D) (nettes de primes de remboursement)", "D", "sub"),
        R("", "TOTAL I — RESSOURCES STABLES (A + B + C + D)", "TOTAL_I", "total"),
        L("II", "EMPLOIS STABLES DE L'EXERCICE (FLUX)", "", "", "", "", s="section"),
        E("", "ACQUISITIONS ET AUGMENTATIONS D'IMMOBILISATIONS (E)", "E", "sub"),
        E("", "Acquisitions d'immobilisations incorporelles", "acq_inc"), E("", "Acquisitions d'immobilisations corporelles", "acq_corp"),
        E("", "Acquisitions d'immobilisations financières", "acq_fin"), E("", "Augmentation des créances immobilisées", "aug_crea"),
        E("", "REMBOURSEMENT DES CAPITAUX PROPRES (F)", "F", "sub"),
        E("", "REMBOURSEMENT DES DETTES DE FINANCEMENT (G)", "G", "sub"),
        E("", "EMPLOIS EN NON-VALEURS (H)", "H", "sub"),
        E("", "TOTAL II — EMPLOIS STABLES (E + F + G + H)", "TOTAL_II", "total"),
    ]
    dbfg = mn["bfg"] - mp["bfg"]
    dtn = mn["tn"] - mp["tn"]
    lignes.append(L("III", "VARIATION DU BESOIN DE FINANCEMENT GLOBAL (B.F.G.)",
                    -dbfg if dbfg < 0 else "", dbfg if dbfg > 0 else "", "", "", s="sub"))
    lignes.append(L("IV", "VARIATION DE LA TRÉSORERIE", -dtn if dtn < 0 else "", dtn if dtn > 0 else "", "", "", s="sub"))
    tot_r = fn["TOTAL_I"] + (-dbfg if dbfg < 0 else ZERO) + (-dtn if dtn < 0 else ZERO)
    tot_e = fn["TOTAL_II"] + (dbfg if dbfg > 0 else ZERO) + (dtn if dtn > 0 else ZERO)
    lignes.append(L("", "TOTAL GÉNÉRAL", tot_r, tot_e, "", "", s="total"))
    return {"code": "T5", "numero": 5, "ref": "Tableau de financement",
            "titre": "Tableau de financement de l'exercice", "mode": "auto",
            "colonnes": [col("Réf.", T), col("Masses / Désignation", T), col(f"Exercice {x.fy.code} (a)"),
                         col(f"Exercice précédent (b)"), col("Variation : emplois (c)"), col("Variation : ressources (d)")],
            "lignes": lignes,
            "note": "Partie II : flux calculés à partir des mouvements de l'exercice (hors à-nouveaux). "
                    "L'égalité des totaux suppose des écritures d'inventaire complètes ; à vérifier par l'expert-comptable."}


# =========================================================================== Tableaux manuels A1–A3

def t_manuel(code, numero, ref, titre, colonnes, defaults=None, note=None):
    def build(x):
        rows = x.bloc(code, "lignes", len(colonnes), defaults)
        return {"code": code, "numero": numero, "ref": ref, "titre": titre, "mode": "manuel",
                "colonnes": [col(c, t) for c, t in colonnes], "lignes": [{"bloc": "lignes"}],
                "blocs": {"lignes": {"titre": "", "colonnes": [c for c, _ in colonnes],
                                     "types": [t for _, t in colonnes], "lignes": rows}},
                "note": note or "Informations à compléter : elles ne proviennent pas de la comptabilité."}
    return build


A1_DEFAULTS = [
    ["I. ACTIF IMMOBILISÉ", ""], ["A. Évaluation à l'entrée", ""], ["1. Immobilisations en non-valeurs", ""],
    ["2. Immobilisations incorporelles", ""], ["3. Immobilisations corporelles", ""], ["4. Immobilisations financières", ""],
    ["B. Corrections de valeur", ""], ["1. Méthodes d'amortissement", ""], ["2. Méthodes d'évaluation des provisions pour dépréciation", ""],
    ["3. Méthodes de détermination des écarts de conversion – actif", ""],
    ["II. ACTIF CIRCULANT (hors trésorerie)", ""], ["A. Évaluation à l'entrée", ""], ["1. Stocks", ""], ["2. Créances", ""],
    ["3. Titres et valeurs de placement", ""], ["B. Corrections de valeur", ""],
    ["III. FINANCEMENT PERMANENT", ""], ["1. Méthodes de réévaluation", ""], ["2. Méthodes d'évaluation des provisions réglementées", ""],
    ["3. Dettes de financement permanent", ""], ["4. Méthodes d'évaluation des provisions durables pour risques et charges", ""],
    ["IV. PASSIF CIRCULANT (hors trésorerie)", ""], ["1. Dettes du passif circulant", ""],
    ["2. Méthodes d'évaluation des autres provisions pour risques et charges", ""],
    ["V. TRÉSORERIE", ""], ["1. Trésorerie – Actif", ""], ["2. Trésorerie – Passif", ""],
]
A2_DEFAULTS = [["I. Dérogations aux principes comptables fondamentaux", "", ""],
               ["II. Dérogations aux méthodes d'évaluation", "", ""],
               ["III. Dérogations aux règles d'établissement et de présentation des états de synthèse", "", ""]]
A3_DEFAULTS = [["I. Changements affectant les méthodes d'évaluation", "", ""],
               ["II. Changements affectant les règles de présentation", "", ""]]


# =========================================================================== B1, B2, B2 bis, B3, B4

def t_b1(x):
    rows = x.par_compte4(x.fy, ["21"])
    lignes = [L(k, x.label4(k), d - c) for k, (d, c) in rows.items() if d - c]
    lignes.append(L("", "TOTAL", sum((r["c"][2] for r in lignes), ZERO), s="total"))
    return {"code": "T9", "numero": 9, "ref": "ETIC B1", "titre": "Détail des non-valeurs", "mode": "auto",
            "colonnes": [col("Compte principal", T), col("Intitulé", T), col("Montant")], "lignes": lignes}


def t_b2(x):
    an = x.par_compte4(x.fy, ["21", "22", "23"], an=True)
    mv = x.par_compte4(x.fy, ["21", "22", "23"], an=False)
    lignes = []
    tot = [ZERO] * 8
    for pref, titre in [("21", "IMMOBILISATIONS EN NON-VALEURS"), ("22", "IMMOBILISATIONS INCORPORELLES"),
                        ("23", "IMMOBILISATIONS CORPORELLES")]:
        keys = sorted(k for k in set(an) | set(mv) if k.startswith(pref))
        sub = [ZERO] * 8
        rows = []
        for k in keys:
            ad, ac = an.get(k, (ZERO, ZERO))
            md, mc = mv.get(k, (ZERO, ZERO))
            v = [ad - ac, md, ZERO, ZERO, mc, ZERO, ZERO, ad - ac + md - mc]
            rows.append(L(f"{k} {x.label4(k)}", *v))
            sub = [a + b for a, b in zip(sub, v)]
        lignes.append(L(titre, *sub, s="sub"))
        lignes += rows
        tot = [a + b for a, b in zip(tot, sub)]
    lignes.append(L("TOTAL", *tot, s="total"))
    return {"code": "T10", "numero": 10, "ref": "ETIC B2", "titre": "Tableau des immobilisations (autres que financières)",
            "mode": "auto",
            "colonnes": [col("Nature", T), col("Montant brut début exercice"), col("Augmentation : acquisition"),
                         col("Augmentation : production par l'entreprise"), col("Augmentation : virement"),
                         col("Diminution : cession"), col("Diminution : retrait"), col("Diminution : virement"),
                         col("Montant brut fin d'exercice")],
            "lignes": lignes,
            "note": "Début d'exercice = à-nouveaux ; acquisitions = débits de l'exercice ; cessions = crédits de l'exercice. "
                    "Production immobilisée, virements et retraits : à reclasser si nécessaire."}


def t_b2bis(x):
    an = x.par_compte4(x.fy, ["28"], an=True)
    mv = x.par_compte4(x.fy, ["28"], an=False)
    lignes, tot = [], [ZERO] * 4
    for k in sorted(set(an) | set(mv)):
        ad, ac = an.get(k, (ZERO, ZERO))
        md, mc = mv.get(k, (ZERO, ZERO))
        v = [ac - ad, mc, md, ac - ad + mc - md]
        lignes.append(L(f"{k} {x.label4(k)}", *v))
        tot = [a + b for a, b in zip(tot, v)]
    lignes.append(L("TOTAL", *tot, s="total"))
    return {"code": "T11", "numero": 11, "ref": "ETIC B2 bis", "titre": "Tableau des amortissements", "mode": "auto",
            "colonnes": [col("Nature", T), col("Cumul début exercice (1)"), col("Dotation de l'exercice (2)"),
                         col("Amortissements sur immobilisations sorties (3)"), col("Cumul d'amortissement fin d'exercice (1 + 2 − 3)")],
            "lignes": lignes}


def t_b3(x):
    cats = [("Immobilisations incorporelles", "22", "282", "6511", "7511"),
            ("Immobilisations corporelles", "23", "283", "6512", "7512"),
            ("Immobilisations financières", "24", "29", "6513", "7513")]
    lignes, tot = [], [ZERO] * 6
    for lab, brut_p, am_p, vna_p, prod_p in cats:
        brut = x.dc(x.fy, [brut_p] if brut_p != "24" else ["24", "25"], an=False)[1]
        amort = x.dc(x.fy, [am_p], an=False)[0] if am_p != "29" else ZERO
        vna = x.solde_d(x.fy, [vna_p])
        prod = x.solde_c(x.fy, [prod_p])
        if not any([brut, amort, vna, prod]):
            continue
        pv, mv_ = (prod - vna, ZERO) if prod >= vna else (ZERO, vna - prod)
        v = [brut, amort, vna, prod, pv, mv_]
        lignes.append(L("Exercice", lab, *v))
        tot = [a + b for a, b in zip(tot, v)]
    lignes.append({"bloc": "detail"})
    det = x.bloc("T12", "detail", 8)
    tot = [a + bloc_total(det, i + 2) for i, a in enumerate(tot)]
    lignes.append(L("", "TOTAL", *tot, s="total"))
    cols = ["Date de cession ou de retrait", "Compte principal", "Montant brut", "Amortissements cumulés",
            "Valeur nette d'amortissements", "Produit de cession", "Plus-values", "Moins-values"]
    types = [T, T, M, M, M, M, M, M]
    return {"code": "T12", "numero": 12, "ref": "ETIC B3",
            "titre": "Tableau des plus ou moins-values sur cessions ou retraits d'immobilisations", "mode": "mixte",
            "colonnes": [col(c, t) for c, t in zip(cols, types)], "lignes": lignes,
            "blocs": {"detail": {"titre": "Détail des cessions (facultatif, à compléter)", "colonnes": cols,
                                 "types": types, "lignes": det}},
            "note": "Lignes « Exercice » : totaux calculés à partir des comptes 651x, 751x, 28x et 2x de l'exercice."}


def t_b4(x):
    rows = x.par_compte4(x.fy, ["25"])
    cols = ["Raison sociale de la société émettrice", "Secteur d'activité", "Capital social",
            "Participation au capital %", "Prix d'acquisition global", "Valeur comptable nette",
            "Extrait : date de clôture", "Extrait : situation nette", "Extrait : résultat net", "Produits inscrits au CPC"]
    types = [T, T, M, T, M, M, T, M, M, M]
    lignes = [L(x.label4(k), "", "", "", d - c, d - c, "", "", "", "") for k, (d, c) in rows.items() if d - c]
    lignes.append({"bloc": "titres"})
    det = x.bloc("T13", "titres", len(cols))
    tot_acq = sum((r["c"][4] for r in lignes if "c" in r), ZERO) + bloc_total(det, 4)
    tot_vcn = sum((r["c"][5] for r in lignes if "c" in r), ZERO) + bloc_total(det, 5)
    lignes.append(L("TOTAL", "", "", "", tot_acq, tot_vcn, "", "", "", "", s="total"))
    return {"code": "T13", "numero": 13, "ref": "ETIC B4", "titre": "Tableau des titres de participation", "mode": "mixte",
            "colonnes": [col(c, t) for c, t in zip(cols, types)], "lignes": lignes,
            "blocs": {"titres": {"titre": "Participations (informations sur les sociétés émettrices)", "colonnes": cols,
                                 "types": types, "lignes": det}}}


# =========================================================================== B5 provisions

def _provisions_split(x, fy, prefixes):
    """Dotations / reprises de l'exercice ventilées selon la contrepartie (exploitation, financière, non courante)."""
    dot = {"e": ZERO, "f": ZERO, "n": ZERO}
    rep = {"e": ZERO, "f": ZERO, "n": ZERO}
    lines = x.qs(fy, prefixes, an=False).select_related("ecriture")
    for l in lines:
        contre = set(LigneEcriture.objects.filter(ecriture_id=l.ecriture_id).values_list("compte__numero", flat=True))
        if l.credit:
            k = "f" if any(n.startswith("639") for n in contre) else "n" if any(n.startswith("659") for n in contre) else "e"
            dot[k] += l.credit
        elif l.debit:
            k = "f" if any(n.startswith("739") for n in contre) else "n" if any(n.startswith("759") for n in contre) else "e"
            rep[k] += l.debit
    return dot, rep


def t_b5(x):
    spec = [("1", "Provisions pour dépréciation de l'actif immobilisé", ["29"]),
            ("2", "Provisions réglementées", ["135", "138"]),
            ("3", "Provisions durables pour risques et charges", ["15"]),
            ("A", "SOUS-TOTAL (A)", None),
            ("4", "Provisions pour dépréciation de l'actif circulant (hors trésorerie)", ["39"]),
            ("5", "Autres provisions pour risques et charges", ["45"]),
            ("6", "Provisions pour dépréciation des comptes de trésorerie", ["59"]),
            ("B", "SOUS-TOTAL (B)", None), ("AB", "TOTAL (A + B)", None)]
    lignes, sub, tot = [], [ZERO] * 8, [ZERO] * 8
    for ref, lab, pref in spec:
        if pref is None:
            if ref == "AB":
                lignes.append(L(ref, lab, *tot, s="total"))
            else:
                lignes.append(L(ref, lab, *sub, s="sub"))
                tot = [a + b for a, b in zip(tot, sub)]
                sub = [ZERO] * 8
            continue
        debut = x.solde_c(x.fy, pref, an=True)
        dot, rep = _provisions_split(x, x.fy, pref)
        fin = x.solde_c(x.fy, pref)
        v = [debut, dot["e"], dot["f"], dot["n"], rep["e"], rep["f"], rep["n"], fin]
        lignes.append(L(ref, lab, *v))
        sub = [a + b for a, b in zip(sub, v)]
    return {"code": "T14", "numero": 14, "ref": "ETIC B5", "titre": "Tableau des provisions", "mode": "auto",
            "colonnes": [col("Réf.", T), col("Nature", T), col("Montant début exercice"), col("Dotations d'exploitation"),
                         col("Dotations financières"), col("Dotations non courantes"), col("Reprises d'exploitation"),
                         col("Reprises financières"), col("Reprises non courantes"), col("Montant fin d'exercice")],
            "lignes": lignes,
            "note": "Dotations et reprises ventilées selon la contrepartie de l'écriture (comptes 619/639/659 et 719/739/759)."}


# =========================================================================== B6 / B7

def t_b6(x):
    spec = [("section", "DE L'ACTIF IMMOBILISÉ", None, None),
            ("", "Prêts immobilisés", ["241"], "long"), ("", "Autres créances financières", ["248"], "long"),
            ("section", "DE L'ACTIF CIRCULANT", None, None),
            ("", "Fournisseurs débiteurs", ["341"], "court"), ("", "Clients et comptes rattachés", ["342"], "court"),
            ("", "Personnel", ["343"], "court"), ("", "État", ["344", "345"], "etat"),
            ("", "Comptes d'associés", ["346"], "court"), ("", "Autres débiteurs", ["348"], "court"),
            ("", "Comptes de régularisation – actif", ["349"], "court")]
    lignes, tot = [], [ZERO] * 8
    for st, lab, pref, kind in spec:
        if pref is None:
            lignes.append(L(lab, *[""] * 8, s="section"))
            continue
        total = x.solde_d(x.fy, pref)
        effets = x.solde_d(x.fy, ["3425"]) if "342" in pref else ZERO
        v = [total, total if kind == "long" else ZERO, total if kind != "long" else ZERO, ZERO, ZERO,
             total if kind == "etat" else ZERO, ZERO, effets]
        lignes.append(L(lab, *v))
        tot = [a + b for a, b in zip(tot, v)]
    lignes.append(L("TOTAL", *tot, s="total"))
    return {"code": "T15", "numero": 15, "ref": "ETIC B6", "titre": "Tableau des créances", "mode": "auto",
            "colonnes": [col("Créances", T), col("Total"), col("Plus d'un an"), col("Moins d'un an"),
                         col("Échues et non recouvrées"), col("Montants en devises"),
                         col("Montants sur l'État et organismes publics"), col("Montants sur les entreprises liées"),
                         col("Montants représentés par effets")],
            "lignes": lignes,
            "note": "Échéances : créances immobilisées à plus d'un an, créances circulantes à moins d'un an par défaut. "
                    "Colonnes « échues », « devises » et « entreprises liées » à ventiler si nécessaire."}


def t_b7(x):
    spec = [("section", "DE FINANCEMENT", None, None),
            ("", "Emprunts obligataires", ["141"], "long"), ("", "Autres dettes de financement", ["148"], "long"),
            ("section", "DU PASSIF CIRCULANT", None, None),
            ("", "Fournisseurs et comptes rattachés", ["441"], "court"),
            ("", "Clients créditeurs, avances et acomptes", ["442"], "court"),
            ("", "Personnel", ["443"], "court"), ("", "Organismes sociaux", ["444"], "etat"),
            ("", "État", ["445"], "etat"), ("", "Comptes d'associés", ["446"], "court"),
            ("", "Autres créanciers", ["448"], "court"), ("", "Comptes de régularisation – passif", ["449"], "court")]
    lignes, tot = [], [ZERO] * 8
    for st, lab, pref, kind in spec:
        if pref is None:
            lignes.append(L(lab, *[""] * 8, s="section"))
            continue
        total = x.solde_c(x.fy, pref)
        effets = x.solde_c(x.fy, ["4415"]) if "441" in pref else ZERO
        v = [total, total if kind == "long" else ZERO, total if kind != "long" else ZERO, ZERO, ZERO,
             total if kind == "etat" else ZERO, ZERO, effets]
        lignes.append(L(lab, *v))
        tot = [a + b for a, b in zip(tot, v)]
    lignes.append(L("TOTAL", *tot, s="total"))
    return {"code": "T16", "numero": 16, "ref": "ETIC B7", "titre": "Tableau des dettes", "mode": "auto",
            "colonnes": [col("Dettes", T), col("Total"), col("Plus d'un an"), col("Moins d'un an"),
                         col("Échues et non payées"), col("Montants en devises"),
                         col("Montants vis-à-vis de l'État et organismes publics"),
                         col("Montants vis-à-vis des entreprises liées"), col("Montants représentés par effets")],
            "lignes": lignes,
            "note": "Dettes de financement à plus d'un an, dettes circulantes à moins d'un an par défaut ; à ajuster selon les échéanciers."}


# =========================================================================== B8, B9, B10 (manuels à deux blocs)

def t_deux_blocs(code, numero, ref, titre, colonnes, blocs):
    def build(x):
        lignes, bl = [], {}
        for key, btitre in blocs:
            lignes.append(L(btitre, *[""] * (len(colonnes) - 1), s="section"))
            lignes.append({"bloc": key})
            bl[key] = {"titre": btitre, "colonnes": [c for c, _ in colonnes], "types": [t for _, t in colonnes],
                       "lignes": x.bloc(code, key, len(colonnes))}
        return {"code": code, "numero": numero, "ref": ref, "titre": titre, "mode": "manuel",
                "colonnes": [col(c, t) for c, t in colonnes], "lignes": lignes, "blocs": bl,
                "note": "Informations à compléter : elles ne proviennent pas de la comptabilité."}
    return build


# =========================================================================== B11 détail CPC

def t_b11(x):
    lignes = []
    for code, libelle, sens, items in CPC:
        for lib, prefixes in items:
            n = x.par_compte4(x.fy, prefixes)
            p = x.par_compte4(x.prev, prefixes) if x.prev else {}
            keys = sorted(set(n) | set(p))
            if not keys:
                continue
            lignes.append(L("", lib, "", "", s="section"))
            tn = tp = ZERO
            for k in keys:
                vn = (n.get(k, (ZERO, ZERO))[1] - n.get(k, (ZERO, ZERO))[0]) if sens == "P" else (n.get(k, (ZERO, ZERO))[0] - n.get(k, (ZERO, ZERO))[1])
                vp = (p.get(k, (ZERO, ZERO))[1] - p.get(k, (ZERO, ZERO))[0]) if sens == "P" else (p.get(k, (ZERO, ZERO))[0] - p.get(k, (ZERO, ZERO))[1])
                lignes.append(L(k, x.label4(k), vn, vp))
                tn += vn
                tp += vp
            lignes.append(L("", "Total", tn, tp, s="sub"))
    return {"code": "T20", "numero": 20, "ref": "ETIC B11", "titre": "Détail des postes du C.P.C.", "mode": "auto",
            "colonnes": [col("Poste", T), col("Désignation", T), col(f"Exercice {x.fy.code}"),
                         col(f"Exercice précédent{' ' + x.prev.code if x.prev else ''}")],
            "lignes": lignes}


# =========================================================================== B12, B13 (mixtes)

RLINE = ["Intitulé", "Montant"]


def t_b12(x):
    rn = services.cpc(x.company, x.fy)["resultat_net"]
    is_ = x.solde_d(x.fy, ["67"])
    pen = x.solde_d(x.fy, ["6583"])
    reint_c = x.bloc("T21", "reint_courantes", 2)
    reint_n = x.bloc("T21", "reint_non_courantes", 2)
    ded_c = x.bloc("T21", "ded_courantes", 2)
    ded_n = x.bloc("T21", "ded_non_courantes", 2)
    reports = x.bloc("T21", "reports", 2)
    t_plus = (rn if rn > 0 else ZERO) + is_ + pen + bloc_total(reint_c, 1) + bloc_total(reint_n, 1)
    t_moins = (-rn if rn < 0 else ZERO) + bloc_total(ded_c, 1) + bloc_total(ded_n, 1)
    brut = t_plus - t_moins
    rep = bloc_total(reports, 1)
    net = brut - rep if brut > 0 else brut
    lignes = [
        L("I. RÉSULTAT NET COMPTABLE", "", "", s="section"),
        L("Bénéfice net", rn if rn > 0 else ZERO, ""), L("Perte nette", "", -rn if rn < 0 else ZERO),
        L("II. RÉINTÉGRATIONS FISCALES", "", "", s="section"),
        L("1. Courantes", "", "", s="sub"), L("Impôts sur les résultats (compte 67)", is_, ""), {"bloc": "reint_courantes"},
        L("2. Non courantes", "", "", s="sub"), L("Pénalités et amendes fiscales et pénales (compte 6583)", pen, ""),
        {"bloc": "reint_non_courantes"},
        L("III. DÉDUCTIONS FISCALES", "", "", s="section"),
        L("1. Courantes", "", "", s="sub"), {"bloc": "ded_courantes"},
        L("2. Non courantes", "", "", s="sub"), {"bloc": "ded_non_courantes"},
        L("TOTAL", t_plus, t_moins, s="total"),
        L("IV. RÉSULTAT BRUT FISCAL", "", "", s="section"),
        L("Bénéfice brut si T1 > T2 (A)", brut if brut > 0 else "", ""),
        L("Déficit brut fiscal si T2 > T1 (B)", "", -brut if brut < 0 else ""),
        L("V. REPORTS DÉFICITAIRES IMPUTÉS (C)", "", "", s="section"), {"bloc": "reports"},
        L("VI. RÉSULTAT NET FISCAL", "", "", s="section"),
        L("Bénéfice net fiscal (A − C)", net if net > 0 else "", ""),
        L("ou déficit net fiscal (B)", "", -net if net < 0 else "", s="total"),
    ]
    mk = lambda t: {"titre": t, "colonnes": RLINE, "types": [T, M]}  # noqa: E731
    return {"code": "T21", "numero": 21, "ref": "ETIC B12",
            "titre": "Passage du résultat net comptable au résultat net fiscal", "mode": "mixte",
            "colonnes": [col("Intitulés", T), col("Montant (+)"), col("Montant (−)")], "lignes": lignes,
            "blocs": {
                "reint_courantes": {**mk("Autres réintégrations courantes"), "lignes": reint_c, "positions": [0, 1]},
                "reint_non_courantes": {**mk("Autres réintégrations non courantes"), "lignes": reint_n, "positions": [0, 1]},
                "ded_courantes": {**mk("Déductions courantes"), "lignes": ded_c, "positions": [0, 2]},
                "ded_non_courantes": {**mk("Déductions non courantes"), "lignes": ded_n, "positions": [0, 2]},
                "reports": {**mk("Reports déficitaires imputés (par exercice)"), "lignes": reports, "positions": [0, 2]},
            },
            "note": "Réintégrations et déductions fiscales à compléter selon la législation en vigueur (à valider par l'expert-comptable)."}


def t_b13(x):
    rc = next(r["montant"] for r in services.cpc(x.company, x.fy)["resultats"] if r["code"] == "VII")
    reint = x.bloc("T22", "reint", 2)
    ded = x.bloc("T22", "ded", 2)
    impot = x.bloc("T22", "impot", 2, [["Impôt théorique sur le résultat courant", ""]])
    regime = x.bloc("T22", "regime", 2)
    imposable = rc + bloc_total(reint, 1) - bloc_total(ded, 1)
    apres = imposable - bloc_total(impot, 1)
    lignes = [
        L("I. DÉTERMINATION DU RÉSULTAT", "", s="section"),
        L("Résultat courant d'après C.P.C. (+ ou −)", rc),
        L("Réintégrations fiscales sur opérations courantes (+)", bloc_total(reint, 1)), {"bloc": "reint"},
        L("Déductions fiscales sur opérations courantes (−)", bloc_total(ded, 1)), {"bloc": "ded"},
        L("Résultat courant théoriquement imposable (=)", imposable, s="sub"),
        {"bloc": "impot"},
        L("Résultat courant après impôts (=)", apres, s="total"),
        L("II. INDICATIONS DU RÉGIME FISCAL ET DES AVANTAGES OCTROYÉS", "", s="section"), {"bloc": "regime"},
    ]
    mk = lambda t, ty=M: {"titre": t, "colonnes": RLINE, "types": [T, ty]}  # noqa: E731
    return {"code": "T22", "numero": 22, "ref": "ETIC B13", "titre": "Détermination du résultat courant après impôts",
            "mode": "mixte", "colonnes": [col("Intitulés", T), col("Montants")], "lignes": lignes,
            "blocs": {"reint": {**mk("Détail des réintégrations"), "lignes": reint},
                      "ded": {**mk("Détail des déductions"), "lignes": ded},
                      "impot": {**mk("Impôt théorique (−)"), "lignes": impot},
                      "regime": {"titre": "Régime fiscal et avantages", "colonnes": ["Indication", "Détail"],
                                 "types": [T, T], "lignes": regime}}}


# =========================================================================== B14 TVA

def t_b14(x):
    def ligne(lab, pref, sens):
        if sens == "C":
            debut = x.solde_c(x.fy, pref, an=True)
            d, c = x.dc(x.fy, pref, an=False)
            ops, decl = c, d
        else:
            debut = x.solde_d(x.fy, pref, an=True)
            d, c = x.dc(x.fy, pref, an=False)
            ops, decl = d, c
        return [lab, debut, ops, decl, debut + ops - decl]
    a = ligne("A. T.V.A. facturée", ["4455"], "C")
    b1 = ligne("Sur charges", ["34552"], "D")
    b2 = ligne("Sur immobilisations", ["34551"], "D")
    b = ["B. T.V.A. récupérable"] + [b1[i] + b2[i] for i in range(1, 5)]
    c = ["C. T.V.A. due ou crédit de T.V.A. = (A − B)"] + [a[i] - b[i] for i in range(1, 5)]
    lignes = [L(*a), L(*b, s="sub"), L(*b1), L(*b2), L(*c, s="total")]
    return {"code": "T23", "numero": 23, "ref": "ETIC B14", "titre": "Détail de la taxe sur la valeur ajoutée", "mode": "auto",
            "colonnes": [col("Nature", T), col("Solde au début de l'exercice (1)"), col("Opérations comptables de l'exercice (2)"),
                         col("Déclarations T.V.A. de l'exercice (3)"), col("Solde fin d'exercice (1 + 2 − 3)")],
            "lignes": lignes,
            "note": "Opérations = mouvements de l'exercice (crédits du 4455, débits du 3455) ; déclarations = mouvements inverses (liquidation de la TVA)."}


# =========================================================================== C1, C2, C3, C4, C5

def t_c1(x):
    cols = [("Nom, prénom ou raison sociale des principaux associés", T), ("Adresse", T),
            ("Nombre de titres — exercice précédent", T), ("Nombre de titres — exercice actuel", T),
            ("Valeur nominale de chaque action ou part sociale", M), ("Capital souscrit", M),
            ("Capital appelé", M), ("Capital libéré", M)]
    rows = x.bloc("T24", "associes", len(cols))
    capital = x.company.capital or ZERO
    lignes = [L(f"Montant du capital : {services_fmt(capital)}", *[""] * 7, s="section"), {"bloc": "associes"},
              L("TOTAL", "", "", "", "", bloc_total(rows, 5), bloc_total(rows, 6), bloc_total(rows, 7), s="total")]
    return {"code": "T24", "numero": 24, "ref": "ETIC C1", "titre": "État de répartition du capital social", "mode": "manuel",
            "colonnes": [col(c, t) for c, t in cols], "lignes": lignes,
            "blocs": {"associes": {"titre": "Associés", "colonnes": [c for c, _ in cols], "types": [t for _, t in cols],
                                   "lignes": rows}},
            "note": "Le capital provient de la fiche société ; la répartition entre associés est à compléter."}


def t_c2(x):
    o116 = x.solde_c(x.fy, ["116"], an=True)
    o118 = x.solde_c(x.fy, ["118"], an=True)
    o119 = x.solde_c(x.fy, ["119"], an=True)
    prelev = x.dc(x.fy, ["114", "115"], an=False)[0]
    autres_o = x.bloc("T25", "autres_origines", 2)
    tot_a = o116 + o118 + o119 + prelev + bloc_total(autres_o, 1)
    res_leg = x.dc(x.fy, ["114"], an=False)[1]
    autres_res = x.dc(x.fy, ["115"], an=False)[1]
    divid = x.dc(x.fy, ["4464"], an=False)[1]
    autres_a = x.bloc("T25", "autres_affectations", 2)
    ran = x.solde_c(x.fy, ["116"])
    tot_b = res_leg + autres_res + divid + bloc_total(autres_a, 1) + ran
    lignes = [
        L("A. ORIGINE DES RÉSULTATS À AFFECTER", "", "B. AFFECTATION DES RÉSULTATS", "", s="section"),
        L("Report à nouveau", o116, "Réserve légale", res_leg),
        L("Résultats nets en instance d'affectation", o118, "Autres réserves", autres_res),
        L("Résultat net de l'exercice", o119, "Tantièmes", ZERO),
        L("Prélèvements sur les réserves", prelev, "Dividendes", divid),
        {"bloc": "autres_origines"}, {"bloc": "autres_affectations"},
        L("", "", "Report à nouveau", ran),
        L("TOTAL A", tot_a, "TOTAL B", tot_b, s="total"),
    ]
    mk = lambda t: {"titre": t, "colonnes": ["Intitulé", "Montant"], "types": [T, M]}  # noqa: E731
    return {"code": "T25", "numero": 25, "ref": "ETIC C2",
            "titre": "Tableau d'affectation des résultats intervenue au cours de l'exercice", "mode": "mixte",
            "colonnes": [col("Origine", T), col("Montant"), col("Affectation", T), col("Montant")], "lignes": lignes,
            "blocs": {"autres_origines": {**mk("Autres prélèvements (origine)"), "lignes": autres_o, "positions": [0, 1]},
                      "autres_affectations": {**mk("Autres affectations"), "lignes": autres_a, "positions": [2, 3]}},
            "note": "Calculé à partir des à-nouveaux (116, 118, 119) et des mouvements de l'exercice sur 114, 115, 116 et 4464."}


def t_c3(x):
    fys = [x.fy, x.prev, x.prev2]

    def v(fy, k):
        if fy is None:
            return ""
        if k == "sn":
            b = services.bilan(x.company, fy)
            cp = sum((l["montant"] for l in b["passif"][0]["lignes"] if l["code"].startswith("A") or l["code"] == "B"), ZERO)
            return cp - x.solde_d(fy, ["21"])
        c = services.cpc(x.company, fy)
        r = {k2["code"]: k2["montant"] for k2 in c["resultats"]}
        if k == "ca":
            return x.solde_c(fy, ["711", "712"])
        if k == "rai":
            return r["XI"]
        if k == "is":
            return x.solde_d(fy, ["67"])
        if k == "dist":
            return x.dc(fy, ["4464"], an=False)[1]
        if k == "nd":
            return c["resultat_net"] - x.dc(fy, ["4464"], an=False)[1]
        if k == "sal":
            return x.solde_d(fy, ["6171"])
        return ""
    rows = [("section", "SITUATION NETTE DE L'ENTREPRISE", None),
            ("", "Capitaux propres plus capitaux propres assimilés moins immobilisations en non-valeurs", "sn"),
            ("section", "OPÉRATIONS ET RÉSULTATS DE L'EXERCICE", None),
            ("", "1. Chiffre d'affaires hors taxes", "ca"), ("", "2. Résultat avant impôts", "rai"),
            ("", "3. Impôts sur les résultats", "is"), ("", "4. Bénéfices distribués", "dist"),
            ("", "5. Résultats non distribués (mis en réserves ou en instance d'affectation)", "nd"),
            ("section", "PERSONNEL", None), ("", "Montant des salaires de l'exercice", "sal")]
    lignes = [L(lab, *[v(fy, k) if k else "" for fy in fys], s=st) for st, lab, k in rows]
    lignes.append({"bloc": "complements"})
    return {"code": "T26", "numero": 26, "ref": "ETIC C3",
            "titre": "Résultats et autres éléments caractéristiques de l'entreprise au cours des trois derniers exercices",
            "mode": "mixte",
            "colonnes": [col("Nature des indications", T), col(f"Exercice {x.fy.code}"),
                         col(f"Exercice {x.prev.code if x.prev else 'N−1'}"), col(f"Exercice {x.prev2.code if x.prev2 else 'N−2'}")],
            "lignes": lignes,
            "blocs": {"complements": {"titre": "Compléments (effectif moyen, résultat par titre, droit de vote…)",
                                      "colonnes": ["Nature", "N", "N−1", "N−2"], "types": [T, M, M, M],
                                      "lignes": x.bloc("T26", "complements", 4, [["Effectif moyen des salariés employés pendant l'exercice", "", "", ""]])}}}


def t_c5(x):
    etab = x.bloc("T28", "etablissement", 2, [["Date d'établissement des états de synthèse", ""]])
    lignes = [L("I. DATATION", "", s="section"),
              L("Date de clôture de l'exercice (1)", f"{x.fy.date_fin:%d/%m/%Y}"), {"bloc": "etablissement"},
              L("II. ÉVÉNEMENTS NÉS POSTÉRIEUREMENT À LA CLÔTURE DE L'EXERCICE", "", s="section"),
              {"bloc": "evenements"}]
    return {"code": "T28", "numero": 28, "ref": "ETIC C5", "titre": "Datation et événements postérieurs", "mode": "mixte",
            "colonnes": [col("Rubrique", T), col("Indication", T)], "lignes": lignes,
            "blocs": {"etablissement": {"titre": "Date d'établissement", "colonnes": ["Rubrique", "Date"], "types": [T, T],
                                        "lignes": etab},
                      "evenements": {"titre": "Événements postérieurs", "colonnes": ["Dates", "Indication des événements (favorables / défavorables)"],
                                     "types": [T, T], "lignes": x.bloc("T28", "evenements", 2)}},
            "note": "(1) Justification en cas de changement de la date de clôture de l'exercice."}


# =========================================================================== Registre

BUILDERS = [
    t_identification, t_bilan_actif, t_bilan_passif, t_cpc, t_esg, t_financement,
    t_manuel("T6", 6, "ETIC A1", "Principales méthodes d'évaluation spécifiques à l'entreprise",
             [("Indication des méthodes d'évaluation appliquées dans l'entreprise", T), ("Méthodes appliquées", T)], A1_DEFAULTS),
    t_manuel("T7", 7, "ETIC A2", "État des dérogations",
             [("Indication des dérogations", T), ("Justification des dérogations", T),
              ("Influence des dérogations sur le patrimoine, la situation financière et les résultats", T)], A2_DEFAULTS),
    t_manuel("T8", 8, "ETIC A3", "État des changements de méthodes",
             [("Nature des changements", T), ("Justification du changement", T),
              ("Influence sur le patrimoine, la situation financière et les résultats", T)], A3_DEFAULTS),
    t_b1, t_b2, t_b2bis, t_b3, t_b4, t_b5, t_b6, t_b7,
    t_deux_blocs("T17", 17, "ETIC B8", "Tableau des sûretés réelles données ou reçues",
                 [("Tiers créditeurs ou tiers débiteurs", T), ("Montant couvert par la sûreté", M),
                  ("Nature (hypothèque, nantissement, gage…)", T), ("Date et lieu d'inscription", T),
                  ("Objet", T), ("Valeur comptable nette de la sûreté à la date de clôture", M)],
                 [("donnees", "Sûretés données"), ("recues", "Sûretés reçues")]),
    t_deux_blocs("T18", 18, "ETIC B9", "Engagements financiers reçus ou donnés hors opérations de crédit-bail",
                 [("Engagements", T), ("Montants exercice", M), ("Montants exercice précédent", M)],
                 [("donnes", "Engagements donnés"), ("recus", "Engagements reçus")]),
    t_manuel("T19", 19, "ETIC B10", "Tableau des biens en crédit-bail",
             [("Rubriques", T), ("Date de la 1re échéance", T), ("Durée du contrat en mois", T),
              ("Valeur estimée du bien à la date du contrat", M), ("Durée théorique d'amortissement du bien", T),
              ("Cumul des exercices précédents des redevances", M), ("Montant de l'exercice des redevances", M),
              ("Redevances restant à payer : à moins d'un an", M), ("Redevances restant à payer : à plus d'un an", M),
              ("Prix d'achat résiduel en fin de contrat", M), ("Observations", T)]),
    t_b11, t_b12, t_b13, t_b14, t_c1, t_c2, t_c3,
    t_manuel("T27", 27, "ETIC C4", "Tableau des opérations en devises comptabilisées pendant l'exercice",
             [("Nature", T), ("Entrée — contre-valeur en dirhams", M), ("Sortie — contre-valeur en dirhams", M)],
             [["Financement permanent", "", ""], ["Immobilisations brutes", "", ""], ["Rentrées sur immobilisations", "", ""],
              ["Remboursement des dettes de financement", "", ""], ["Produits", "", ""], ["Charges", "", ""]]),
    t_c5,
]

CODES = ["ID", "T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "T11", "T12", "T13", "T14", "T15", "T16",
         "T17", "T18", "T19", "T20", "T21", "T22", "T23", "T24", "T25", "T26", "T27", "T28"]
MANUAL_CODES = {"T6", "T7", "T8", "T12", "T13", "T17", "T18", "T19", "T21", "T22", "T24", "T25", "T26", "T27", "T28"}


# Onglets du classeur (comme les modèles de liasse sous Excel : ACTIF, PASSIF, CPC, T04…)
ONGLETS = {"ID": "IDENTIFICATION", "T1": "ACTIF", "T2": "PASSIF", "T3": "CPC", "T20": "DETAIL CPC"}

# En-têtes à deux niveaux : (libellé, première colonne, dernière colonne) + libellés courts des colonnes
PRESENTATION = {
    "T1": ([("EXERCICE", 2, 4), ("EXERCICE PRÉCÉDENT", 5, 5)],
           ["", "ACTIF", "Brut", "Amortissements et provisions", "Net", "Net"]),
    "T2": ([], ["", "PASSIF", "EXERCICE", "EXERCICE PRÉCÉDENT"]),
    "T3": ([("OPÉRATIONS", 2, 3)],
           ["", "DÉSIGNATION", "Propres à l'exercice (1)", "Concernant les exercices précédents (2)",
            "TOTAUX DE L'EXERCICE (3 = 1 + 2)", "TOTAUX DE L'EXERCICE PRÉCÉDENT (4)"]),
}


def liasse(company, fy, codes=None):
    x = Ctx(company, fy)
    out = []
    for b in BUILDERS:
        if codes and getattr(b, "code", None) and b.code not in codes:
            continue
        t = b(x)
        if codes and t["code"] not in codes:
            continue
        t.setdefault("blocs", {})
        t.setdefault("note", "")
        t["onglet"] = ONGLETS.get(t["code"]) or f"T{t['numero']:02d}"
        t["exercice_clos"] = f"{fy.date_fin:%d/%m/%Y}"
        t["identifiant_fiscal"] = company.identifiant_fiscal or ""
        if t["code"] in PRESENTATION:
            ent, courts = PRESENTATION[t["code"]]
            t["entetes"] = [{"label": l, "de": d, "a": f} for l, d, f in ent]
            for c, court in zip(t["colonnes"], courts):
                c["court"] = court
        out.append(t)
    return out


def lignes_rendues(t):
    """Lignes à éditer (export) : blocs saisis insérés à leur place. Retourne [(cellules, style)]."""
    n = len(t["colonnes"])
    out = []
    for l in t["lignes"]:
        if "bloc" in l:
            b = t["blocs"].get(l["bloc"], {})
            pos = b.get("positions") or list(range(len(b.get("colonnes", []))))
            for r in b.get("lignes", []):
                cells = [""] * n
                for i, p in enumerate(pos):
                    if i < len(r) and p < n:
                        v = r[i]
                        cells[p] = dec(v) if b["types"][i] == M and str(v).strip() else v
                out.append((cells, "saisie", None))
        else:
            out.append((l["c"] + [""] * (n - len(l["c"])), l.get("s", ""), l.get("v")))
    return out
