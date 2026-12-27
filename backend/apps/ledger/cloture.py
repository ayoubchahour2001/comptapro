"""
Clôture d'exercice : contrôles préalables, calcul du résultat et génération des
écritures d'à-nouveaux (report des soldes) dans l'exercice suivant (§4).

- Les comptes de bilan (classes 1 à 5) sont reportés avec leur solde, détaillé par tiers.
- Les comptes de gestion (classes 6, 7, 8) ne sont pas reportés : leur solde net (résultat)
  est porté au compte 1181 (bénéfice) ou 1189 (perte), « Résultats nets en instance
  d'affectation ». Règle à confirmer par l'expert-comptable (§32, point 6).
"""
import datetime

from django.core.exceptions import ValidationError
from django.db.models import Sum

from apps.chart.models import Account

from .models import ZERO, Ecriture, Journal, LigneEcriture
from .services import save_ecriture


def controles_cloture(fy):
    errors = []
    nb = Ecriture.objects.filter(fiscal_year=fy, statut=Ecriture.BROUILLARD).count()
    if nb:
        errors.append(f"{nb} écriture(s) en brouillard : validez-les ou supprimez-les avant de clôturer.")
    t = LigneEcriture.objects.filter(ecriture__fiscal_year=fy).aggregate(d=Sum("debit"), c=Sum("credit"))
    if (t["d"] or ZERO) != (t["c"] or ZERO):
        errors.append("Les écritures de l'exercice ne sont pas équilibrées.")
    if errors:
        raise ValidationError({"detail": " ".join(errors)})


def _account(company, base, libelle):
    L = company.longueur_comptes
    numero = base.ljust(L, "0") if L else base
    acc = Account.objects.filter(company=company, numero=numero).first() or \
        Account.objects.filter(company=company, type_compte=Account.GENERAL, numero__startswith=base).order_by("numero").first()
    if acc is None:
        acc = Account.objects.create(company=company, numero=numero, libelle=libelle, classe=base[0])
    return acc


def resultat_exercice(fy):
    t = (LigneEcriture.objects.filter(ecriture__fiscal_year=fy, compte__classe__in=["6", "7", "8"])
         .aggregate(d=Sum("debit"), c=Sum("credit")))
    return (t["c"] or ZERO) - (t["d"] or ZERO)


def generer_anouveaux(fy, user):
    """Crée (ou recrée) l'écriture d'à-nouveaux de l'exercice suivant. Retourne l'écriture ou None."""
    from apps.fiscal.models import FiscalYear
    from apps.fiscal.services import add_months, create_fiscal_year

    company = fy.company
    supprimer_anouveaux(fy)
    rows = (LigneEcriture.objects.filter(ecriture__fiscal_year=fy, compte__classe__in=["1", "2", "3", "4", "5"])
            .values("compte_id", "compte_auxiliaire_id").annotate(d=Sum("debit"), c=Sum("credit"))
            .order_by("compte__numero", "compte_auxiliaire__numero"))
    lignes = []
    for r in rows:
        solde = (r["d"] or ZERO) - (r["c"] or ZERO)
        if solde:
            lignes.append({"compte": r["compte_id"], "compte_auxiliaire": r["compte_auxiliaire_id"],
                           "libelle": f"À-nouveau {fy.code}",
                           "debit": solde if solde > 0 else ZERO, "credit": -solde if solde < 0 else ZERO})
    resultat = resultat_exercice(fy)
    if resultat > 0:
        acc = _account(company, "1181", "Résultats nets en instance d'affectation (solde créditeur)")
        lignes.append({"compte": acc, "libelle": f"Résultat {fy.code} (bénéfice) à affecter", "debit": ZERO, "credit": resultat})
    elif resultat < 0:
        acc = _account(company, "1189", "Résultats nets en instance d'affectation (solde débiteur)")
        lignes.append({"compte": acc, "libelle": f"Résultat {fy.code} (perte) à affecter", "debit": -resultat, "credit": ZERO})
    if len(lignes) < 2:
        return None

    debut = fy.date_fin + datetime.timedelta(days=1)
    suivant = FiscalYear.objects.filter(company=company, date_debut=debut).first()
    if suivant is None:
        fin = add_months(debut, 12) - datetime.timedelta(days=1)
        code = str(fin.year)
        if FiscalYear.objects.filter(company=company, code=code).exists():
            code = f"{debut.year}-{fin.year}"
        suivant = create_fiscal_year(company=company, code=code, date_debut=debut, date_fin=fin, user=user)
    if suivant.est_cloture:
        raise ValidationError({"detail": f"L'{suivant} est déjà clôturé."})
    journal, _ = Journal.objects.get_or_create(
        company=company, code="AN", defaults={"libelle": "À-nouveaux", "type_journal": Journal.ANOUVEAUX})
    if not journal.est_actif:
        journal.est_actif = True
        journal.save(update_fields=["est_actif"])
    ecriture, _ = save_ecriture(
        company=company, user=user, journal=journal, date=suivant.date_debut,
        numero_piece=f"AN-{fy.code}", libelle=f"Report à nouveau de l'exercice {fy.code}",
        lignes=lignes, valider=True, source=Ecriture.ANOUVEAUX, origine_exercice=fy, strict=False,
    )
    return ecriture


def supprimer_anouveaux(fy):
    return Ecriture.objects.filter(origine_exercice=fy, source=Ecriture.ANOUVEAUX).delete()[0]
