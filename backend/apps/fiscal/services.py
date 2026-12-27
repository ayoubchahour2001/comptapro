"""
Règles métier des exercices (§4).

- Pas de chevauchement entre exercices d'une même société.
- Durée maximale : 24 mois (exercice de démarrage allongé) — à confirmer
  avec l'expert-comptable (§32, point 6).
- Clôture dans l'ordre chronologique ; réouverture dans l'ordre inverse.
- Réouverture : permission dédiée + motif obligatoire + journalisation.

À la clôture : contrôles (pas de brouillard, équilibre), puis génération des
à-nouveaux dans l'exercice suivant (apps/ledger/cloture.py). À la réouverture,
les à-nouveaux générés sont supprimés ; ils seront recréés à la prochaine clôture.
"""
import calendar
import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import MOIS, FiscalPeriod, FiscalYear

MAX_MOIS = 24
MIN_MOTIF = 10


def add_months(d, months):
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    return datetime.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def month_end(d):
    return datetime.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def default_bounds(company, year):
    """Bornes par défaut d'un exercice à partir du mois de début de la société."""
    debut = datetime.date(year, company.mois_debut_exercice, 1)
    fin = add_months(debut, 12) - datetime.timedelta(days=1)
    return debut, fin


def validate_bounds(company, date_debut, date_fin, exclude_pk=None):
    errors = {}
    if date_fin <= date_debut:
        errors["date_fin"] = "La date de fin doit être postérieure à la date de début."
    elif add_months(date_debut, MAX_MOIS) <= date_fin:
        errors["date_fin"] = f"Un exercice ne peut pas dépasser {MAX_MOIS} mois."
    if errors:
        raise ValidationError(errors)
    overlap = FiscalYear.objects.filter(company=company, date_debut__lte=date_fin, date_fin__gte=date_debut)
    if exclude_pk:
        overlap = overlap.exclude(pk=exclude_pk)
    other = overlap.first()
    if other:
        raise ValidationError({"date_debut": f"Les dates chevauchent l'{other} "
                                             f"({other.date_debut:%d/%m/%Y} – {other.date_fin:%d/%m/%Y})."})


def build_periods(fiscal_year):
    """Découpe l'exercice en périodes mensuelles (la 1re et la dernière peuvent être partielles)."""
    fiscal_year.periods.all().delete()
    periods, start, n = [], fiscal_year.date_debut, 1
    while start <= fiscal_year.date_fin:
        end = min(month_end(start), fiscal_year.date_fin)
        periods.append(FiscalPeriod(
            fiscal_year=fiscal_year, numero=n, date_debut=start, date_fin=end,
            libelle=f"{MOIS[start.month - 1]} {start.year}",
        ))
        start, n = end + datetime.timedelta(days=1), n + 1
    FiscalPeriod.objects.bulk_create(periods)
    return periods


@transaction.atomic
def create_fiscal_year(*, company, code, date_debut, date_fin, libelle="", user=None):
    if FiscalYear.objects.filter(company=company, code=code).exists():
        raise ValidationError({"code": f"Un exercice « {code} » existe déjà pour cette société."})
    validate_bounds(company, date_debut, date_fin)
    fy = FiscalYear.objects.create(
        company=company, code=code, libelle=libelle or f"Exercice {code}",
        date_debut=date_debut, date_fin=date_fin, created_by=user,
    )
    build_periods(fy)
    return fy


@transaction.atomic
def update_fiscal_year(fy, *, code=None, libelle=None, date_debut=None, date_fin=None):
    if fy.est_cloture:
        raise ValidationError({"detail": "Un exercice clôturé ne peut pas être modifié."})
    new_debut = date_debut or fy.date_debut
    new_fin = date_fin or fy.date_fin
    if code and code != fy.code:
        if FiscalYear.objects.filter(company=fy.company, code=code).exclude(pk=fy.pk).exists():
            raise ValidationError({"code": f"Un exercice « {code} » existe déjà."})
        fy.code = code
    if libelle is not None:
        fy.libelle = libelle
    dates_changed = (new_debut, new_fin) != (fy.date_debut, fy.date_fin)
    if dates_changed:
        if fy.ecritures.exclude(date__gte=new_debut, date__lte=new_fin).exists():
            raise ValidationError({"date_debut": "Des écritures existent en dehors des nouvelles dates."})
        validate_bounds(fy.company, new_debut, new_fin, exclude_pk=fy.pk)
        fy.date_debut, fy.date_fin = new_debut, new_fin
    fy.save()
    if dates_changed:
        build_periods(fy)
    return fy


@transaction.atomic
def close_fiscal_year(fy, *, user):
    fy = FiscalYear.objects.select_for_update().get(pk=fy.pk)
    if fy.est_cloture:
        raise ValidationError({"detail": "Cet exercice est déjà clôturé."})
    earlier_open = FiscalYear.objects.filter(
        company=fy.company, statut=FiscalYear.OUVERT, date_debut__lt=fy.date_debut,
    ).order_by("date_debut").first()
    if earlier_open:
        raise ValidationError({"detail": f"Clôturez d'abord l'{earlier_open} (clôture chronologique)."})
    from apps.ledger.cloture import controles_cloture, generer_anouveaux
    controles_cloture(fy)
    fy.statut = FiscalYear.CLOTURE
    fy.cloture_le = timezone.now()
    fy.cloture_par = user
    fy.save(update_fields=["statut", "cloture_le", "cloture_par"])
    fy.periods.update(est_verrouillee=True)
    fy.anouveaux = generer_anouveaux(fy, user)
    return fy


@transaction.atomic
def reopen_fiscal_year(fy, *, user, motif):
    fy = FiscalYear.objects.select_for_update().get(pk=fy.pk)
    if not fy.est_cloture:
        raise ValidationError({"detail": "Cet exercice n'est pas clôturé."})
    if not motif or len(motif.strip()) < MIN_MOTIF:
        raise ValidationError({"motif": f"Un motif d'au moins {MIN_MOTIF} caractères est obligatoire."})
    later_closed = FiscalYear.objects.filter(
        company=fy.company, statut=FiscalYear.CLOTURE, date_debut__gt=fy.date_debut,
    ).order_by("-date_debut").first()
    if later_closed:
        raise ValidationError({"detail": f"Rouvrez d'abord l'{later_closed} (réouverture dans l'ordre inverse)."})
    from apps.ledger.cloture import supprimer_anouveaux
    fy.anouveaux_supprimes = supprimer_anouveaux(fy)
    fy.statut = FiscalYear.OUVERT
    fy.cloture_le = None
    fy.cloture_par = None
    fy.save(update_fields=["statut", "cloture_le", "cloture_par"])
    fy.periods.update(est_verrouillee=False)
    return fy
