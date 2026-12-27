import calendar
import datetime
from decimal import ROUND_HALF_UP, Decimal

from .models import CONGES_PAR_MOIS, JOURS_MOIS, ZERO, EtatPaie, Salarie

CENT = Decimal("0.01")


def q2(v):
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def premier(mois):
    return mois.replace(day=1)


def present(s, mois):
    fin = mois.replace(day=calendar.monthrange(mois.year, mois.month)[1])
    return s.date_entree <= fin and (s.date_sortie is None or s.date_sortie >= mois)


def jours_ouvrables(s, mois):
    """26 jours ; au prorata calendaire le mois d'entrée ou de sortie."""
    nb = calendar.monthrange(mois.year, mois.month)[1]
    fin = mois.replace(day=nb)
    deb = max(mois, s.date_entree)
    end = min(fin, s.date_sortie or fin)
    if deb == mois and end == fin:
        return JOURS_MOIS
    return q2(JOURS_MOIS * Decimal((end - deb).days + 1) / Decimal(nb))


def calculer_ligne(s, mois, absence=ZERO, primes=ZERO):
    ouvrables = jours_ouvrables(s, mois)
    travailles = max(ZERO, ouvrables - Decimal(absence))
    brut = q2(s.salaire_base * travailles / JOURS_MOIS + Decimal(primes))
    return ouvrables, travailles, brut


def conges(s, jusqua):
    """Congés acquis / pris / restants à la fin du mois `jusqua` (inclus)."""
    etats = EtatPaie.objects.filter(salarie=s, mois__lte=jusqua)
    mois_travailles = etats.filter(jours_travailles__gt=0).count()
    pris = sum((e.jours_conges for e in etats), ZERO)
    acquis = q2(CONGES_PAR_MOIS * mois_travailles)
    return {"initial": s.conges_initial, "acquis": acquis, "pris": pris, "restants": s.conges_initial + acquis - pris}


def etat_mois(company, mois):
    mois = premier(mois)
    existants = {e.salarie_id: e for e in EtatPaie.objects.filter(company=company, mois=mois)}
    lignes = []
    for s in Salarie.objects.filter(company=company).order_by("nom", "prenom"):
        e = existants.get(s.id)
        if e is None and not present(s, mois):
            continue
        ouvrables, trav, brut = calculer_ligne(s, mois, e.jours_absence if e else ZERO, e.primes if e else ZERO)
        c = conges(s, mois)
        lignes.append({
            "salarie": s.id, "cin": s.cin, "cnss": s.cnss, "nom": s.nom, "prenom": s.prenom, "poste": s.poste,
            "date_entree": s.date_entree, "salaire_base": s.salaire_base, "jours_ouvrables": ouvrables,
            "jours_absence": e.jours_absence if e else ZERO, "jours_conges": e.jours_conges if e else ZERO,
            "jours_travailles": e.jours_travailles if e else trav, "primes": e.primes if e else ZERO,
            "salaire_brut": e.salaire_brut if e else brut, "brut_calcule": brut, "brut_manuel": e.brut_manuel if e else False,
            "salaire_net": e.salaire_net if e else ZERO, "notes": e.notes if e else "",
            "conges_restants": c["restants"] if e else c["restants"] + CONGES_PAR_MOIS,
            "enregistre": e is not None,
        })
    tot = {k: sum((Decimal(l[k]) for l in lignes), ZERO) for k in ("salaire_brut", "salaire_net", "primes", "jours_absence")}
    return {"mois": mois, "lignes": lignes, "totaux": tot, "enregistre": bool(existants)}


def enregistrer_mois(company, user, mois, lignes):
    from rest_framework.exceptions import ValidationError
    from apps.ledger.services import to_decimal
    mois = premier(mois)
    sal = {s.id: s for s in Salarie.objects.filter(company=company)}
    errs = []
    for i, l in enumerate(lignes):
        s = sal.get(int(l.get("salarie") or 0))
        if s is None:
            errs.append(f"Ligne {i + 1} : salarié introuvable.")
            continue
        try:
            absence = to_decimal(l.get("jours_absence") or 0)
            pris = to_decimal(l.get("jours_conges") or 0)
            primes = to_decimal(l.get("primes") or 0)
            net = to_decimal(l.get("salaire_net") or 0)
            brut_in = l.get("salaire_brut")
            brut_saisi = to_decimal(brut_in) if brut_in not in (None, "") else None
        except ValueError as exc:
            errs.append(f"{s} : {exc}")
            continue
        ouvrables = jours_ouvrables(s, mois)
        if absence < 0 or absence > ouvrables:
            errs.append(f"{s} : jours d'absence entre 0 et {ouvrables}.")
            continue
        if pris < 0:
            errs.append(f"{s} : congés pris négatifs.")
            continue
        _, trav, brut = calculer_ligne(s, mois, absence, primes)
        manuel = bool(l.get("brut_manuel")) and brut_saisi is not None
        EtatPaie.objects.update_or_create(salarie=s, mois=mois, defaults={
            "company": company, "jours_absence": absence, "jours_conges": pris, "jours_travailles": trav,
            "primes": primes, "salaire_brut": brut_saisi if manuel else brut, "brut_manuel": manuel,
            "salaire_net": net, "notes": (l.get("notes") or "")[:200], "updated_by": user})
    if errs:
        raise ValidationError({"lignes": errs})
    return etat_mois(company, mois)


def fiche(s):
    etats = list(EtatPaie.objects.filter(salarie=s).order_by("mois"))
    today = datetime.date.today()
    c = conges(s, today)
    return {
        "salarie": s.id, "historique": [{
            "mois": e.mois, "jours_absence": e.jours_absence, "jours_conges": e.jours_conges,
            "jours_travailles": e.jours_travailles, "primes": e.primes, "salaire_brut": e.salaire_brut,
            "salaire_net": e.salaire_net} for e in etats],
        "conges": c,
        "totaux": {"primes": sum((e.primes for e in etats), ZERO), "absences": sum((e.jours_absence for e in etats), ZERO),
                   "brut": sum((e.salaire_brut for e in etats), ZERO), "net": sum((e.salaire_net for e in etats), ZERO)},
        "anciennete_mois": (today.year - s.date_entree.year) * 12 + today.month - s.date_entree.month,
    }
