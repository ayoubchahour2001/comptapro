"""
Lettrage (rapprochement) des lignes d'un compte : factures ↔ règlements.

Un lettrage regroupe des lignes d'un même compte (ou d'un même compte de tiers) dont
le total débit est égal au total crédit. Chaque lettrage reçoit un code unique pour
ce compte : A, B, … Z, AA, AB, … ZZ, AAA…
"""
import datetime
import itertools
import string

from django.db import transaction
from django.db.models import Sum
from rest_framework.exceptions import ValidationError

from .models import LigneEcriture

LETTRES = string.ascii_uppercase


def _codes():
    for n in (1, 2, 3):
        for t in itertools.product(LETTRES, repeat=n):
            yield "".join(t)


def cle(ligne):
    """Compte de lettrage d'une ligne : le tiers s'il y en a un, sinon le compte général."""
    return ("aux", ligne.compte_auxiliaire_id) if ligne.compte_auxiliaire_id else ("gen", ligne.compte_id)


def _qs_cle(company, k):
    qs = LigneEcriture.objects.filter(company=company)
    if k[0] == "aux":
        return qs.filter(compte_auxiliaire_id=k[1])
    return qs.filter(compte_id=k[1], compte_auxiliaire__isnull=True)


def code_suivant(company, k):
    used = set(_qs_cle(company, k).exclude(lettrage="").values_list("lettrage", flat=True).distinct())
    for c in _codes():
        if c not in used:
            return c
    raise ValidationError({"detail": "Plus de code de lettrage disponible pour ce compte."})


@transaction.atomic
def lettrer(company, ligne_ids, partiel=False):
    ids = {int(i) for i in ligne_ids}
    lignes = list(LigneEcriture.objects.select_for_update(of=("self",)).filter(company=company, pk__in=ids)
                  .select_related("compte", "compte_auxiliaire"))
    if len(lignes) < 2 or len(lignes) != len(ids):
        raise ValidationError({"detail": "Sélectionnez au moins deux lignes du compte."})
    cles = {cle(l) for l in lignes}
    if len(cles) > 1:
        raise ValidationError({"detail": "Les lignes doivent toutes appartenir au même compte (ou au même tiers)."})
    deja = [l for l in lignes if l.lettrage]
    if deja:
        raise ValidationError({"detail": f"{len(deja)} ligne(s) déjà lettrée(s) ({deja[0].lettrage}) : délettrez-les d'abord."})
    d = sum((l.debit for l in lignes), 0)
    c = sum((l.credit for l in lignes), 0)
    if d != c and not partiel:
        raise ValidationError({"detail": f"Lettrage déséquilibré : débit {d:.2f} ≠ crédit {c:.2f} (écart {abs(d - c):.2f})."
                                         " Ajoutez les lignes manquantes ou cochez « lettrage partiel »."})
    k = cles.pop()
    code = code_suivant(company, k)
    if d != c:
        code = code.lower()  # lettrage partiel : code en minuscules (convention usuelle)
    LigneEcriture.objects.filter(pk__in=ids).update(lettrage=code, date_lettrage=datetime.date.today())
    return {"code": code, "lignes": len(ids), "debit": d, "credit": c, "equilibre": d == c}


@transaction.atomic
def delettrer(company, ligne_ids):
    lignes = list(LigneEcriture.objects.filter(company=company, pk__in=ligne_ids).exclude(lettrage=""))
    if not lignes:
        raise ValidationError({"detail": "Aucune ligne lettrée sélectionnée."})
    n = 0
    for k, code in {(cle(l), l.lettrage) for l in lignes}:
        n += _qs_cle(company, k).filter(lettrage=code).update(lettrage="", date_lettrage=None)
    return {"lignes": n}


def cle_compte(account):
    return ("aux", account.id) if account.type_compte == "auxiliaire" else ("gen", account.id)


@transaction.atomic
def lettrage_auto(company, k):
    """Lettre automatiquement les paires débit / crédit de même montant non lettrées (dans l'ordre des dates)."""
    n = 0
    for a, b in lettrable_auto(company, k):
        lettrer(company, [a, b])
        n += 1
    return {"paires": n}


def lettrable_auto(company, k):
    """Paires facture / règlement de même montant non lettrées."""
    qs = _qs_cle(company, k).filter(lettrage="")
    debits = {}
    for l in qs.filter(debit__gt=0).order_by("ecriture__date"):
        debits.setdefault(l.debit, []).append(l.id)
    out = []
    for l in qs.filter(credit__gt=0).order_by("ecriture__date"):
        if debits.get(l.credit):
            out.append([debits[l.credit].pop(0), l.id])
    return out


def situation(company, k, date_fin=None):
    qs = _qs_cle(company, k)
    if date_fin:
        qs = qs.filter(ecriture__date__lte=date_fin)
    t = qs.aggregate(d=Sum("debit"), c=Sum("credit"))
    nl = qs.filter(lettrage="").aggregate(d=Sum("debit"), c=Sum("credit"))
    return {"debit": t["d"] or 0, "credit": t["c"] or 0, "non_lettre_debit": nl["d"] or 0,
            "non_lettre_credit": nl["c"] or 0, "nb_non_lettrees": qs.filter(lettrage="").count()}

