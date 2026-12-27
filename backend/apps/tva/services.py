"""
TVA : comptabilisation des factures, règlements et calcul de la déclaration.

Comptes utilisés (CGNC) : 4455 TVA facturée, 34552 TVA récupérable sur charges,
34551 TVA récupérable sur immobilisations, 4456 TVA due, 3456 crédit de TVA.

Deux régimes de calcul :
  - « encaissements » (régime de droit commun au Maroc) : la TVA facturée est due au
    mois de l'encaissement, la TVA sur achats est déductible au mois du paiement ;
  - « débits » (option) : date de la facture.
Une facture saisie par le module Factures porte sa date de paiement ; une écriture
saisie directement (journal, import) est retenue à sa date et signalée.

⚠ À faire valider par l'expert-comptable (prorata de déduction, régimes particuliers,
retenues à la source et autoliquidation non traités).
"""
import datetime
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from rest_framework.exceptions import ValidationError

from apps.chart.models import Account
from apps.ledger.models import Ecriture, Journal, LigneEcriture
from apps.ledger.services import save_ecriture, to_decimal

from .models import TAUX_TVA, DeclarationTVA, Facture, FactureLigne

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def q2(v):
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def fr(v):
    return f"{Decimal(v):,.2f}".replace(",", " ").replace(".", ",")


# --------------------------------------------------------------------------- comptes / journaux

def compte_prefixe(company, prefix, libelle):
    qs = Account.objects.filter(company=company, type_compte=Account.GENERAL, est_actif=True,
                                numero__startswith=prefix)
    acc = sorted(qs, key=lambda a: (len(a.numero.rstrip("0")), a.numero))
    if not acc:
        raise ValidationError({"detail": f"Compte {prefix} ({libelle}) introuvable dans le plan comptable : créez-le."})
    return acc[0]


def journal_type(company, type_journal, journal_id=None):
    qs = Journal.objects.filter(company=company, est_actif=True)
    if journal_id:
        j = qs.filter(pk=journal_id).first()
        if j is None:
            raise ValidationError({"journal": "Journal invalide."})
        return j
    j = qs.filter(type_journal=type_journal).order_by("code").first()
    if j is None:
        raise ValidationError({"journal": f"Aucun journal de type « {type_journal} » : créez-le dans Gestion des journaux."})
    return j


def snap_taux(t):
    """Ramène un taux calculé (TVA / HT) au taux légal le plus proche (20, 14, 10, 7)."""
    for ref in TAUX_TVA:
        if abs(t - ref) <= Decimal("0.6"):
            return ref
    return q2(t)


# --------------------------------------------------------------------------- factures

def _tiers_ok(tiers, type_facture):
    num = tiers.numero
    if tiers.type_compte == Account.AUXILIAIRE:
        coll = tiers.compte_collectif
        num = coll.numero if coll else ""
    attendu = "342" if type_facture == Facture.VENTE else "441"
    return num.startswith(attendu) or (tiers.type_compte == Account.AUXILIAIRE and num[:2] in ("34", "44"))


@transaction.atomic
def enregistrer_facture(company, user, data, instance=None):
    type_facture = data.get("type_facture") or (instance.type_facture if instance else None)
    if type_facture not in (Facture.ACHAT, Facture.VENTE):
        raise ValidationError({"type_facture": "Type de facture invalide."})
    errors = {}
    numero = str(data.get("numero") or "").strip()
    if not numero:
        errors["numero"] = "Numéro de facture obligatoire."
    try:
        date = datetime.date.fromisoformat(str(data.get("date")))
    except ValueError:
        errors["date"] = "Date invalide."
        date = None
    echeance = data.get("echeance") or None
    tiers = Account.objects.filter(company=company, pk=data.get("tiers")).select_related("compte_collectif").first()
    if tiers is None:
        errors["tiers"] = "Choisissez le " + ("client." if type_facture == Facture.VENTE else "fournisseur.")
    elif not _tiers_ok(tiers, type_facture):
        errors["tiers"] = (f"{tiers.numero} n'est pas un compte " +
                           ("client (3421…)." if type_facture == Facture.VENTE else "fournisseur (4411…)."))
    elif tiers.type_collectif:
        errors["tiers"] = f"{tiers.numero} est un compte collectif : choisissez le tiers (ou créez-le)."
    lignes_in = [l for l in (data.get("lignes") or []) if str(l.get("montant_ht") or "").strip() or l.get("compte")]
    if not lignes_in:
        errors["lignes"] = ["Ajoutez au moins une ligne (compte, montant HT, taux)."]
    lignes, line_err = [], []
    for i, l in enumerate(lignes_in):
        p = f"Ligne {i + 1} : "
        compte = Account.objects.filter(company=company, pk=l.get("compte")).first()
        try:
            ht = q2(to_decimal(l.get("montant_ht")))
            taux = to_decimal(l.get("taux_tva") if l.get("taux_tva") not in (None, "") else "20")
        except ValueError as exc:
            line_err.append(p + str(exc))
            continue
        if compte is None:
            line_err.append(p + "compte manquant.")
            continue
        classe = compte.numero[:1]
        if type_facture == Facture.VENTE and classe != "7":
            line_err.append(p + f"{compte.numero} n'est pas un compte de produit (classe 7).")
        if type_facture == Facture.ACHAT and classe not in ("6", "2", "3"):
            line_err.append(p + f"{compte.numero} n'est pas un compte de charge (6), d'immobilisation (2) ou de stock (3).")
        if ht <= 0:
            line_err.append(p + "montant HT doit être positif.")
        if taux < 0 or taux > 100:
            line_err.append(p + "taux de TVA invalide.")
        lignes.append({"compte": compte, "libelle": (l.get("libelle") or "")[:200], "ht": ht, "taux": taux,
                       "tva": q2(ht * taux / 100)})
    if line_err:
        errors["lignes"] = line_err
    if errors:
        raise ValidationError(errors)

    total_ht = sum((l["ht"] for l in lignes), ZERO)
    total_tva = sum((l["tva"] for l in lignes), ZERO)
    total_ttc = total_ht + total_tva
    journal = journal_type(company, type_facture, data.get("journal") or (instance.journal_id if instance else None))
    libelle = (data.get("libelle") or "").strip() or f"{'Facture' if type_facture == Facture.VENTE else 'Achat'} {tiers.libelle}"
    lib = f"{tiers.libelle} — fact. {numero}"[:200]

    # écriture : TVA regroupée par taux (et par nature pour les achats)
    ec = []
    if type_facture == Facture.VENTE:
        ec.append({"compte": tiers.id, "debit": total_ttc, "credit": 0, "libelle": lib, "echeance": echeance})
        for l in lignes:
            ec.append({"compte": l["compte"].id, "credit": l["ht"], "debit": 0, "libelle": l["libelle"] or lib})
        c4455 = compte_prefixe(company, "4455", "TVA facturée")
        par_taux = OrderedDict()
        for l in lignes:
            if l["tva"]:
                b, t = par_taux.get(l["taux"], (ZERO, ZERO))
                par_taux[l["taux"]] = (b + l["ht"], t + l["tva"])
        for taux, (base, tva) in par_taux.items():
            ec.append({"compte": c4455.id, "credit": tva, "debit": 0, "libelle": f"TVA {fr(taux)} % — {lib}"[:200],
                       "taux_tva": taux, "base_ht": base})
    else:
        for l in lignes:
            ec.append({"compte": l["compte"].id, "debit": l["ht"], "credit": 0, "libelle": l["libelle"] or lib})
        par = OrderedDict()
        for l in lignes:
            if l["tva"]:
                nature = "immo" if l["compte"].numero.startswith("2") else "charges"
                b, t = par.get((nature, l["taux"]), (ZERO, ZERO))
                par[(nature, l["taux"])] = (b + l["ht"], t + l["tva"])
        for (nature, taux), (base, tva) in par.items():
            acc = (compte_prefixe(company, "34551", "TVA récupérable sur immobilisations") if nature == "immo"
                   else compte_prefixe(company, "34552", "TVA récupérable sur charges"))
            ec.append({"compte": acc.id, "debit": tva, "credit": 0, "libelle": f"TVA {fr(taux)} % — {lib}"[:200],
                       "taux_tva": taux, "base_ht": base})
        ec.append({"compte": tiers.id, "credit": total_ttc, "debit": 0, "libelle": lib, "echeance": echeance})

    if instance is not None and instance.ecriture_id and instance.ecriture.statut == Ecriture.VALIDEE:
        raise ValidationError({"detail": "Cette facture est comptabilisée dans une écriture validée : elle ne peut plus "
                                         "être modifiée (passez une extourne ou un avoir)."})
    ecriture, warnings = save_ecriture(
        company=company, user=user, journal=journal, date=date, numero_piece=numero[:30], reference=numero[:60],
        libelle=libelle, lignes=ec, instance=instance.ecriture if instance and instance.ecriture_id else None,
        valider=bool(data.get("valider")))
    f = instance or Facture(company=company, type_facture=type_facture, created_by=user)
    f.numero, f.date, f.echeance, f.tiers, f.libelle, f.journal, f.ecriture = numero, date, echeance, tiers, libelle, journal, ecriture
    f.total_ht, f.total_tva, f.total_ttc = total_ht, total_tva, total_ttc
    try:
        with transaction.atomic():
            f.save()
    except IntegrityError:
        raise ValidationError({"numero": f"La facture n° {numero} existe déjà pour {tiers.libelle}."})
    f.lignes.all().delete()
    FactureLigne.objects.bulk_create([
        FactureLigne(facture=f, ordre=i, compte=l["compte"], libelle=l["libelle"], montant_ht=l["ht"],
                     taux_tva=l["taux"], montant_tva=l["tva"]) for i, l in enumerate(lignes)])
    return f, warnings


@transaction.atomic
def supprimer_facture(facture):
    for e in (facture.ecriture, facture.ecriture_reglement):
        if e is not None and e.statut == Ecriture.VALIDEE:
            raise ValidationError({"detail": "Facture comptabilisée (écriture validée) : suppression impossible. "
                                             "Passez un avoir ou une extourne."})
    for e in (facture.ecriture_reglement, facture.ecriture):
        if e is not None:
            e.delete()
    facture.delete()


@transaction.atomic
def regler_facture(facture, user, *, date, mode, comptabiliser=True, journal_id=None):
    if facture.ecriture_reglement_id:
        raise ValidationError({"detail": "Cette facture a déjà un règlement comptabilisé."})
    try:
        date = datetime.date.fromisoformat(str(date))
    except ValueError:
        raise ValidationError({"date": "Date de paiement invalide."})
    if mode not in dict(Facture.MODES_PAIEMENT):
        raise ValidationError({"mode": "Mode de paiement invalide."})
    if date < facture.date:
        raise ValidationError({"date": "La date de paiement précède la date de la facture."})
    facture.date_paiement, facture.mode_paiement = date, mode
    if comptabiliser:
        company = facture.company
        journal = journal_type(company, "caisse" if mode == Facture.ESPECES else "banque", journal_id)
        treso = journal.compte_contrepartie or compte_prefixe(company, "5161" if mode == Facture.ESPECES else "5141",
                                                              "trésorerie")
        lib = f"Règlement {facture.tiers.libelle} — fact. {facture.numero}"[:200]
        if facture.type_facture == Facture.VENTE:
            lignes = [{"compte": treso.id, "debit": facture.total_ttc, "credit": 0, "libelle": lib},
                      {"compte": facture.tiers_id, "credit": facture.total_ttc, "debit": 0, "libelle": lib}]
        else:
            lignes = [{"compte": facture.tiers_id, "debit": facture.total_ttc, "credit": 0, "libelle": lib},
                      {"compte": treso.id, "credit": facture.total_ttc, "debit": 0, "libelle": lib}]
        e, _ = save_ecriture(company=company, user=user, journal=journal, date=date,
                             numero_piece=f"R-{facture.numero}"[:30], reference=facture.numero[:60], libelle=lib,
                             lignes=lignes)
        facture.ecriture_reglement = e
        _lettrer_reglement(facture, e)
    facture.save()
    return facture


def _ligne_tiers(ecriture, tiers):
    if ecriture is None:
        return None
    qs = ecriture.lignes.filter(lettrage="")
    return (qs.filter(compte_auxiliaire=tiers) if tiers.type_compte == Account.AUXILIAIRE else qs.filter(compte=tiers)).first()


def _lettrer_reglement(facture, reglement):
    """Rapproche (lettre) la ligne du tiers de la facture avec celle de son règlement."""
    from apps.ledger.lettrage import lettrer
    a, b = _ligne_tiers(facture.ecriture, facture.tiers), _ligne_tiers(reglement, facture.tiers)
    if a is not None and b is not None and a.debit + a.credit == b.debit + b.credit:
        lettrer(facture.company, [a.id, b.id])


@transaction.atomic
def annuler_reglement(facture):
    e = facture.ecriture_reglement
    if e is not None and e.statut != Ecriture.VALIDEE:
        codes = list(e.lignes.exclude(lettrage="").values_list("id", flat=True))
        if codes:
            from apps.ledger.lettrage import delettrer
            delettrer(facture.company, codes)
    if e is not None:
        if e.statut == Ecriture.VALIDEE:
            raise ValidationError({"detail": "Le règlement est dans une écriture validée : passez une extourne."})
        facture.ecriture_reglement = None
        facture.save(update_fields=["ecriture_reglement"])
        e.delete()
    facture.date_paiement, facture.mode_paiement = None, ""
    facture.save(update_fields=["date_paiement", "mode_paiement", "updated_at"])
    return facture


# --------------------------------------------------------------------------- périodes

def periodes(fy, periodicite):
    out = []
    d = fy.date_debut.replace(day=1)
    step = 3 if periodicite == DeclarationTVA.TRIMESTRIELLE else 1
    if step == 3:
        d = d.replace(month=((d.month - 1) // 3) * 3 + 1)
    while d <= fy.date_fin:
        m = d.month + step
        nxt = datetime.date(d.year + (m - 1) // 12, (m - 1) % 12 + 1, 1)
        fin = nxt - datetime.timedelta(days=1)
        deb = max(d, fy.date_debut)
        fin = min(fin, fy.date_fin)
        label = (f"{(d.month - 1) // 3 + 1}e trimestre {d.year}" if step == 3 else f"{MOIS[d.month - 1].capitalize()} {d.year}")
        if step == 3 and d.month == 1:
            label = f"1er trimestre {d.year}"
        out.append({"debut": deb, "fin": fin, "label": label})
        d = nxt
    return out


# --------------------------------------------------------------------------- calcul

MODE_JOURNAL = {"caisse": Facture.ESPECES, "banque": Facture.VIREMENT}


def paiements_lettrage(company, ecriture_ids, racine):
    """Date et mode de paiement des écritures saisies hors module Factures, retrouvés par le lettrage :
    la ligne du tiers (342 / 441 ou compte auxiliaire) lettrée avec un règlement d'une autre écriture."""
    tiers = (LigneEcriture.objects.filter(ecriture_id__in=ecriture_ids).exclude(lettrage="")
             .filter(Q(compte__numero__startswith=racine) | Q(compte_auxiliaire__isnull=False))
             .values("ecriture_id", "compte_id", "compte_auxiliaire_id", "lettrage"))
    out = {}
    for t in tiers:
        qs = LigneEcriture.objects.filter(company=company, lettrage=t["lettrage"]).exclude(ecriture_id=t["ecriture_id"])
        qs = (qs.filter(compte_auxiliaire_id=t["compte_auxiliaire_id"]) if t["compte_auxiliaire_id"]
              else qs.filter(compte_id=t["compte_id"], compte_auxiliaire__isnull=True))
        reg = qs.select_related("ecriture__journal").order_by("-ecriture__date").first()
        if reg is not None:
            out[t["ecriture_id"]] = (reg.ecriture.date, MODE_JOURNAL.get(reg.ecriture.journal.type_journal, Facture.AUTRE))
    return out


def _tva_lignes(company, prefix, debut, fin, mode, racine):
    """Lignes de TVA retenues pour la période et, pour les écritures hors module Factures, leur paiement
    retrouvé par lettrage {ecriture_id: (date, mode)}."""
    qs = (LigneEcriture.objects.filter(company=company, compte__numero__startswith=prefix)
          .exclude(ecriture__source=Ecriture.ANOUVEAUX)
          .filter(ecriture__declaration_tva__isnull=True)
          .select_related("compte", "ecriture", "ecriture__journal", "ecriture__facture"))
    if mode != DeclarationTVA.ENCAISSEMENTS:
        lignes = list(qs.filter(ecriture__date__range=(debut, fin)).order_by("ecriture__date", "ecriture_id", "ordre"))
        return lignes, paiements_lettrage(company, {l.ecriture_id for l in lignes if not _facture(l.ecriture)}, racine)
    qs = qs.filter(Q(ecriture__facture__date_paiement__range=(debut, fin)) |
                   Q(ecriture__facture__isnull=True, ecriture__date__range=(debut - datetime.timedelta(days=400), fin)))
    lignes = list(qs.order_by("ecriture__date", "ecriture_id", "ordre"))
    pay = paiements_lettrage(company, {l.ecriture_id for l in lignes if not _facture(l.ecriture)}, racine)
    garde = []
    for l in lignes:
        if _facture(l.ecriture) is None:
            p = pay.get(l.ecriture_id)
            d = p[0] if p else l.ecriture.date  # non rapprochée : retenue à sa date
            if not (debut <= d <= fin):
                continue
        garde.append(l)
    return garde, pay


def _facture(ecriture):
    return getattr(ecriture, "facture", None)


def _bases(ecriture_ids, prefixes):
    """Base HT par écriture (somme des lignes des comptes de charges / produits / immobilisations / stocks),
    pour les écritures saisies sans taux. Les comptes de TVA (345, 445) ne sont jamais dans la base."""
    out = {}
    rows = (LigneEcriture.objects.filter(ecriture_id__in=ecriture_ids)
            .values("ecriture_id", "compte__numero", "debit", "credit"))
    for r in rows:
        if r["compte__numero"].startswith(prefixes):
            out[r["ecriture_id"]] = out.get(r["ecriture_id"], ZERO) + (r["debit"] or ZERO) - (r["credit"] or ZERO)
    return out


def _tiers_ecriture(ecriture_ids, racine):
    """Nom, IF et ICE du tiers de chaque écriture : ligne sur un compte de tiers (racine 342 clients,
    441 fournisseurs) ou portant un compte auxiliaire — jamais les comptes de TVA."""
    out = {}
    rows = (LigneEcriture.objects.filter(ecriture_id__in=ecriture_ids)
            .filter(Q(compte__numero__startswith=racine) | Q(compte_auxiliaire__isnull=False))
            .select_related("compte", "compte_auxiliaire").order_by("ordre"))
    for l in rows:
        a = l.compte_auxiliaire or l.compte
        prio = 0 if l.compte.numero.startswith(racine) else 1
        cur = out.get(l.ecriture_id)
        if cur is None or prio < cur["_p"]:
            out[l.ecriture_id] = {"nom": a.libelle, "numero": a.numero, "if": a.identifiant_fiscal, "ice": a.ice, "_p": prio}
    return out


def credit_anterieur(company, debut):
    prev = (DeclarationTVA.objects.filter(company=company, fin__lt=debut,
                                          statut__in=[DeclarationTVA.VALIDEE, DeclarationTVA.DEPOSEE])
            .order_by("-fin").first())
    if prev is not None:
        return prev.credit_reporter, f"déclaration {prev.debut:%m/%Y}" + (f"–{prev.fin:%m/%Y}" if prev.fin.month != prev.debut.month else "")
    t = (LigneEcriture.objects.filter(company=company, compte__numero__startswith="3456", ecriture__date__lt=debut)
         .aggregate(d=Sum("debit"), c=Sum("credit")))
    solde = (t["d"] or ZERO) - (t["c"] or ZERO)
    return (solde if solde > 0 else ZERO), "solde du compte 3456"


def calculer(company, debut, fin, mode=DeclarationTVA.ENCAISSEMENTS, periodicite=None, edits=None):
    """edits : corrections du relevé saisies à l'écran {clé: {designation, prorata}} et {"regime": "1"|"2"}."""
    avert = []
    brouillards = set()
    sans_facture = 0
    non_rapproche = 0
    edits = edits or {}
    if periodicite is None:
        periodicite = DeclarationTVA.TRIMESTRIELLE if (fin - debut).days > 40 else DeclarationTVA.MENSUELLE
    regime = str(edits.get("regime") or ("2" if periodicite == DeclarationTVA.TRIMESTRIELLE else "1"))

    # ---- TVA facturée (collectée)
    coll, pay_v = _tva_lignes(company, "4455", debut, fin, mode, "342")
    bases7 = _bases({l.ecriture_id for l in coll if l.taux_tva is None}, ("7",))
    clients = _tiers_ecriture({l.ecriture_id for l in coll}, "342")
    nb_sans_taux = {}
    for l in coll:
        if l.taux_tva is None:
            nb_sans_taux[l.ecriture_id] = nb_sans_taux.get(l.ecriture_id, 0) + 1
    par_taux = OrderedDict()
    operations = []
    for l in coll:
        tva = l.credit - l.debit
        e = l.ecriture
        if e.statut == Ecriture.BROUILLARD:
            brouillards.add(e.id)
        f = _facture(e)
        if f is None:
            sans_facture += 1
        pv = pay_v.get(e.id)
        if l.taux_tva is not None:
            taux, base, estime = l.taux_tva, (l.base_ht if l.base_ht is not None else q2(tva * 100 / l.taux_tva) if l.taux_tva else ZERO), False
        else:
            base_e = -bases7.get(e.id, ZERO)
            if nb_sans_taux.get(e.id) == 1 and base_e:
                taux, base = snap_taux(tva * 100 / base_e), base_e
            else:
                taux, base = Decimal("20"), q2(tva * 5)
            estime = True
        k = str(q2(taux))
        b, t = par_taux.get(k, (ZERO, ZERO))
        par_taux[k] = (b + base, t + tva)
        c = clients.get(e.id, {})
        operations.append({"ecriture_id": e.id, "date": e.date, "journal": e.journal.code, "piece": e.numero_piece,
                           "tiers": c.get("nom", ""), "ice": c.get("ice", ""), "libelle": e.libelle,
                           "base_ht": base, "taux": taux, "tva": tva, "taux_estime": estime,
                           "date_paiement": f.date_paiement if f else (pv[0] if pv else None),
                           "facture_id": f.id if f else None,
                           "brouillard": e.statut == Ecriture.BROUILLARD})
    collectee = sum((t for _, t in par_taux.values()), ZERO)

    # ---- TVA récupérable (déductible) : relevé des déductions
    ded, pay_a = _tva_lignes(company, "3455", debut, fin, mode, "441")
    sans = {l.ecriture_id for l in ded if l.taux_tva is None}
    bases6, bases2 = _bases(sans, ("6", "31")), _bases(sans, ("2",))
    fournisseurs = _tiers_ecriture({l.ecriture_id for l in ded}, "441")
    nb_sans_taux = {}
    for l in ded:
        if l.taux_tva is None:
            nb_sans_taux[l.ecriture_id] = nb_sans_taux.get(l.ecriture_id, 0) + 1
    releve = []
    tot = {"charges": [ZERO, ZERO], "immobilisations": [ZERO, ZERO]}
    for l in ded:
        tva = l.debit - l.credit
        e = l.ecriture
        if e.statut == Ecriture.BROUILLARD:
            brouillards.add(e.id)
        f = _facture(e)
        pa = pay_a.get(e.id)
        if f is None:
            sans_facture += 1
            if pa is None:
                non_rapproche += 1
        nature = "immobilisations" if l.compte.numero.startswith("34551") else "charges"
        if l.taux_tva is not None:
            taux, base, estime = l.taux_tva, (l.base_ht if l.base_ht is not None else q2(tva * 100 / l.taux_tva) if l.taux_tva else ZERO), False
        else:
            base_e = (bases2 if nature == "immobilisations" else bases6).get(e.id, ZERO)
            if nb_sans_taux.get(e.id) == 1 and base_e:
                taux, base = snap_taux(tva * 100 / base_e), base_e
            else:
                taux, base = Decimal("20"), q2(tva * 5)
            estime = True
        tot[nature][0] += base
        tot[nature][1] += tva
        fo = fournisseurs.get(e.id, {})
        dpai = f.date_paiement if f else (pa[0] if pa else None)
        mode_code = (f.mode_paiement if f else (pa[1] if pa else "")) or ""
        cle = f"{e.id}-{q2(taux)}-{l.compte_id}"
        ed = edits.get(cle) or {}
        designation = ed.get("designation") or (f.libelle if f and f.libelle else e.libelle)
        prorata = ed.get("prorata") if ed.get("prorata") not in (None, "") else "100"
        mois_ref = dpai if (mode == DeclarationTVA.ENCAISSEMENTS and dpai) else (f.date if f else e.date)
        releve.append({
            "cle": cle, "ecriture_id": e.id, "facture_id": f.id if f else None, "nature": nature,
            "compte": l.compte.numero, "piece": e.numero_piece,
            "numero_facture": (f.numero if f else (e.reference or e.numero_piece)), "date_facture": f.date if f else e.date,
            "fournisseur": fo.get("nom", ""), "fournisseur_compte": fo.get("numero", ""),
            "if": fo.get("if", ""), "ice": fo.get("ice", ""),
            "designation": designation, "base_ht": base, "taux": taux, "tva": tva, "ttc": base + tva,
            "mois": MOIS[mois_ref.month - 1], "regime": regime, "prorata": str(prorata),
            "date_paiement": dpai, "mode_code": mode_code,
            "mode_paiement": dict(Facture.MODES_PAIEMENT).get(mode_code, ""),
            "taux_estime": estime, "brouillard": e.statut == Ecriture.BROUILLARD,
        })
    deductible = tot["charges"][1] + tot["immobilisations"][1]

    credit_ant, credit_src = credit_anterieur(company, debut)
    net = collectee - deductible - credit_ant
    tva_due, credit_reporter = (net, ZERO) if net > 0 else (ZERO, -net)

    # ---- informations
    if brouillards:
        avert.append(f"{len(brouillards)} écriture(s) en brouillard incluse(s) : validez-les avant de déposer la déclaration.")
    if sans_facture:
        avert.append(f"{sans_facture} ligne(s) de TVA viennent d'écritures saisies hors module Factures : taux déduit du HT "
                     "de l'écriture, date de paiement reprise du lettrage (Rapprochement).")
    if non_rapproche:
        avert.append(f"{non_rapproche} facture(s) d'achat non rapprochée(s) de leur paiement : retenues à leur date, sans date ni "
                     "mode de paiement. Lettrez-les dans « Rapprochement » pour compléter le relevé.")
    attente = {}
    if mode == DeclarationTVA.ENCAISSEMENTS:
        for t in (Facture.VENTE, Facture.ACHAT):
            qs = Facture.objects.filter(company=company, type_facture=t, date__lte=fin).filter(
                Q(date_paiement__isnull=True) | Q(date_paiement__gt=fin))
            attente[t] = {"nombre": qs.count(), "tva": qs.aggregate(s=Sum("total_tva"))["s"] or ZERO}
        if attente[Facture.VENTE]["nombre"]:
            avert.append(f"{attente['vente']['nombre']} facture(s) de vente non encaissée(s) à fin de période : "
                         f"TVA de {fr(attente['vente']['tva'])} exigible au mois de l'encaissement.")
        if attente[Facture.ACHAT]["nombre"]:
            avert.append(f"{attente['achat']['nombre']} facture(s) d'achat non payée(s) : TVA de "
                         f"{fr(attente['achat']['tva'])} déductible au mois du paiement.")

    return {
        "debut": debut, "fin": fin, "mode": mode, "periodicite": periodicite, "regime": regime,
        "collectee": {"par_taux": [{"taux": Decimal(k), "base_ht": b, "tva": t} for k, (b, t) in
                                   sorted(par_taux.items(), key=lambda kv: -Decimal(kv[0]))],
                      "total_ht": sum((b for b, _ in par_taux.values()), ZERO), "total": collectee,
                      "operations": operations},
        "deductible": {"charges": {"base_ht": tot["charges"][0], "tva": tot["charges"][1]},
                       "immobilisations": {"base_ht": tot["immobilisations"][0], "tva": tot["immobilisations"][1]},
                       "total": deductible, "releve": releve},
        "credit_anterieur": credit_ant, "credit_anterieur_source": credit_src,
        "tva_due": tva_due, "credit_reporter": credit_reporter,
        "attente": attente, "avertissements": avert, "brouillards": len(brouillards),
    }


def jsonable(v):
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    return v


# --------------------------------------------------------------------------- déclaration

@transaction.atomic
def liquider(declaration, user):
    """Écriture de liquidation au journal OD, à la date de fin de période."""
    if declaration.ecriture_id:
        raise ValidationError({"detail": "L'écriture de liquidation est déjà passée."})
    company = declaration.company
    d = declaration.donnees
    if not d:
        raise ValidationError({"detail": "Déclaration non calculée."})
    lignes = []
    lib = f"Liquidation TVA {declaration.debut:%m/%Y}" + (f" – {declaration.fin:%m/%Y}" if declaration.periodicite == DeclarationTVA.TRIMESTRIELLE else "")
    # débit des comptes 4455 et crédit des comptes 3455 utilisés, compte par compte
    sums = {}
    ids = [o["ecriture_id"] for o in d["collectee"]["operations"]] + [r["ecriture_id"] for r in d["deductible"]["releve"]]
    for l in LigneEcriture.objects.filter(ecriture_id__in=ids).filter(
            Q(compte__numero__startswith="4455") | Q(compte__numero__startswith="3455")):
        sums[l.compte_id] = sums.get(l.compte_id, ZERO) + l.credit - l.debit
    for compte_id, s in sums.items():
        if s > 0:
            lignes.append({"compte": compte_id, "debit": s, "credit": 0, "libelle": lib})
        elif s < 0:
            lignes.append({"compte": compte_id, "credit": -s, "debit": 0, "libelle": lib})
    if declaration.credit_anterieur:
        lignes.append({"compte": compte_prefixe(company, "3456", "crédit de TVA").id, "credit": declaration.credit_anterieur,
                       "debit": 0, "libelle": f"{lib} — imputation du crédit antérieur"})
    if declaration.tva_due:
        lignes.append({"compte": compte_prefixe(company, "4456", "TVA due").id, "credit": declaration.tva_due, "debit": 0,
                       "libelle": f"{lib} — TVA due"})
    if declaration.credit_reporter:
        lignes.append({"compte": compte_prefixe(company, "3456", "crédit de TVA").id, "debit": declaration.credit_reporter,
                       "credit": 0, "libelle": f"{lib} — crédit à reporter"})
    if len(lignes) < 2:
        raise ValidationError({"detail": "Rien à liquider sur cette période (aucune TVA)."})
    e, _ = save_ecriture(company=company, user=user, journal=journal_type(company, "od"), date=declaration.fin,
                         numero_piece=f"TVA{declaration.debut:%Y%m}", reference="Déclaration TVA", libelle=lib,
                         lignes=lignes)
    declaration.ecriture = e
    declaration.save(update_fields=["ecriture", "updated_at"])
    return e
