"""
Règles métier des journaux et écritures (§7, §8, §26).

Toute écriture passe par `save_ecriture` qui contrôle :
- au moins deux lignes, montants positifs, une seule colonne par ligne ;
- équilibre Total débit = Total crédit ;
- date comprise dans un exercice OUVERT de la société, période non verrouillée ;
- journal actif ; comptes actifs, de la société, compte auxiliaire obligatoire
  sur un compte collectif ;
- signale (sans bloquer) les doublons possibles.
"""
import re
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.chart.models import Account
from apps.fiscal.models import FiscalYear

from .models import ZERO, Ecriture, Journal, LigneEcriture

DEFAULT_JOURNALS = [
    ("VE", "Ventes", Journal.VENTE),
    ("AC", "Achats", Journal.ACHAT),
    ("BQ", "Banque", Journal.BANQUE),
    ("CA", "Caisse", Journal.CAISSE),
    ("OD", "Opérations diverses", Journal.OD),
    ("PA", "Paie", Journal.PAIE),
    ("IM", "Importations", Journal.IMPORT),
    ("AN", "À-nouveaux", Journal.ANOUVEAUX),
]


def create_default_journals(company):
    """Crée les journaux standards (§7.1) s'ils n'existent pas. Retourne le nombre créé."""
    created = 0
    pad = lambda n: n.ljust(company.longueur_comptes, "0") if company.longueur_comptes else n  # noqa: E731
    tresor = {
        Journal.BANQUE: Account.objects.filter(company=company, numero=pad("5141")).first(),
        Journal.CAISSE: Account.objects.filter(company=company, numero=pad("5161")).first(),
    }
    for code, libelle, type_j in DEFAULT_JOURNALS:
        _, was_created = Journal.objects.get_or_create(
            company=company, code=code,
            defaults={"libelle": libelle, "type_journal": type_j, "compte_contrepartie": tresor.get(type_j)},
        )
        created += was_created
    return created


def fr(v):
    """12 500,50 (format français pour les messages)."""
    return f"{Decimal(v):,.2f}".replace(",", "\u00a0").replace(".", ",")


def to_decimal(value):
    """Accepte 12500.5, "12 500,50", "12500.50", None."""
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, (int, float)):
        d = Decimal(str(value))
    else:
        s = re.sub(r"[\s  ]", "", str(value))
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", ".")
        try:
            d = Decimal(s)
        except InvalidOperation:
            raise ValueError(f"Montant invalide : « {value} »")
    return d.quantize(Decimal("0.01"))


def fiscal_year_for(company, date):
    return FiscalYear.objects.filter(company=company, date_debut__lte=date, date_fin__gte=date).first()


def check_date_ouverte(company, date, allow_closed=False):
    fy = fiscal_year_for(company, date)
    if fy is None:
        raise ValidationError({"date": f"Aucun exercice ne couvre le {date:%d/%m/%Y}."})
    if fy.est_cloture and not allow_closed:
        raise ValidationError({"date": f"L'{fy} est clôturé : aucune écriture ne peut y être enregistrée."})
    if not allow_closed and fy.periods.filter(date_debut__lte=date, date_fin__gte=date, est_verrouillee=True).exists():
        raise ValidationError({"date": "La période de cette date est verrouillée."})
    return fy


def _as_account(company, value):
    if value is None or value == "":
        return None
    if isinstance(value, Account):
        return value
    try:
        return Account.objects.filter(company=company, pk=int(value)).select_related("compte_collectif").first()
    except (TypeError, ValueError):
        return None


def resolve_line(company, raw, index, strict=True):
    """Valide une ligne brute {compte, compte_auxiliaire, libelle, debit, credit, echeance}."""
    errors = []
    prefix = f"Ligne {index + 1} : "
    compte = _as_account(company, raw.get("compte"))
    aux = _as_account(company, raw.get("compte_auxiliaire"))

    # Une ligne saisie avec seulement un compte auxiliaire prend son collectif.
    if compte is not None and compte.type_compte == Account.AUXILIAIRE:
        aux, compte = compte, compte.compte_collectif
    if compte is None and aux is not None:
        compte = aux.compte_collectif

    if compte is None:
        errors.append(prefix + "compte manquant ou inexistant.")
    else:
        if compte.company_id != company.id:
            errors.append(prefix + "compte d'une autre société.")
        elif not compte.est_actif and strict:
            errors.append(prefix + f"le compte {compte.numero} est désactivé.")
        if compte.type_collectif and aux is None and strict:
            errors.append(prefix + f"{compte.numero} ({compte.libelle}) est un compte collectif : choisissez le "
                          f"client / fournisseur concerné (compte de tiers) ou créez-le avec « + Nouveau sous-compte ».")
    if aux is not None:
        if aux.company_id != company.id or aux.type_compte != Account.AUXILIAIRE:
            errors.append(prefix + "compte auxiliaire invalide.")
        elif compte is not None and aux.compte_collectif_id != compte.id:
            errors.append(prefix + f"le tiers {aux.numero} n'est pas rattaché au compte {compte.numero}.")
        elif not aux.est_actif and strict:
            errors.append(prefix + f"le tiers {aux.numero} est désactivé.")
    try:
        debit = to_decimal(raw.get("debit"))
        credit = to_decimal(raw.get("credit"))
    except ValueError as exc:
        errors.append(prefix + str(exc))
        debit = credit = ZERO
    if debit < 0 or credit < 0:
        errors.append(prefix + "les montants doivent être positifs.")
    if debit and credit:
        errors.append(prefix + "une ligne ne peut pas avoir à la fois un débit et un crédit.")
    if not debit and not credit:
        errors.append(prefix + "montant nul.")
    return errors, {
        "compte": compte, "compte_auxiliaire": aux, "libelle": (raw.get("libelle") or "")[:200],
        "piece": str(raw.get("piece") or "").strip()[:30],
        "debit": debit, "credit": credit, "echeance": raw.get("echeance") or None,
        "taux_tva": _opt_decimal(raw.get("taux_tva")), "base_ht": _opt_decimal(raw.get("base_ht")),
    }


def _opt_decimal(v):
    if v in (None, ""):
        return None
    try:
        return to_decimal(v)
    except ValueError:
        return None


def find_duplicates(company, journal, numero_piece, total, fiscal_year, exclude_pk=None):
    qs = Ecriture.objects.filter(company=company, fiscal_year=fiscal_year, journal=journal,
                                 numero_piece__iexact=numero_piece)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return list(qs[:5])


@transaction.atomic
def save_ecriture(*, company, user, journal, date, numero_piece, lignes, reference="", libelle="",
                  instance=None, valider=False, source=Ecriture.SAISIE, allow_closed=False,
                  origine_exercice=None, extourne_de=None, strict=True):
    """Crée ou remplace une écriture en brouillard. Retourne (ecriture, avertissements)."""
    errors = {}
    if instance is not None and instance.statut == Ecriture.VALIDEE:
        raise ValidationError({"detail": "Une écriture validée ne peut plus être modifiée. Utilisez l'extourne."})
    if journal is None or journal.company_id != company.id:
        raise ValidationError({"journal": "Journal invalide."})
    if not journal.est_actif:
        errors["journal"] = f"Le journal {journal.code} est désactivé."
    if not numero_piece or not str(numero_piece).strip():
        errors["numero_piece"] = "Numéro de pièce obligatoire."
    if not date:
        errors["date"] = "Date obligatoire."
    if errors:
        raise ValidationError(errors)
    fy = check_date_ouverte(company, date, allow_closed=allow_closed)

    line_errors, clean = [], []
    for i, raw in enumerate(lignes or []):
        errs, data = resolve_line(company, raw, i, strict=strict)
        line_errors += errs
        clean.append(data)
    if len(clean) < 2:
        line_errors.append("Une écriture comporte au moins deux lignes.")
    total_d = sum((c["debit"] for c in clean), ZERO)
    total_c = sum((c["credit"] for c in clean), ZERO)
    if not line_errors and total_d != total_c:
        line_errors.append(f"Écriture déséquilibrée : débit {fr(total_d)} ≠ crédit {fr(total_c)} "
                           f"(différence {fr(abs(total_d - total_c))}).")
    if line_errors:
        raise ValidationError({"lignes": line_errors})

    numero_piece = str(numero_piece).strip()
    warnings = []
    dups = find_duplicates(company, journal, numero_piece, total_d, fy, exclude_pk=instance.pk if instance else None)
    if dups:
        warnings.append(f"Doublon possible : la pièce {numero_piece} existe déjà dans le journal {journal.code} "
                        f"({', '.join(f'{d.date:%d/%m/%Y}' for d in dups)}).")

    if instance is None:
        instance = Ecriture(company=company, created_by=user)
    instance.fiscal_year = fy
    instance.journal = journal
    instance.date = date
    instance.numero_piece = numero_piece
    instance.reference = (reference or "")[:60]
    instance.libelle = (libelle or "")[:200]
    instance.total = total_d
    instance.source = source
    instance.origine_exercice = origine_exercice
    instance.extourne_de = extourne_de
    if valider:
        instance.statut = Ecriture.VALIDEE
        instance.validated_at = timezone.now()
        instance.validated_by = user
    instance.save()
    instance.lignes.all().delete()
    LigneEcriture.objects.bulk_create([
        LigneEcriture(ecriture=instance, company=company, ordre=i, **{
            **c, "libelle": c["libelle"] or instance.libelle, "piece": c["piece"] or instance.numero_piece,
        }) for i, c in enumerate(clean)
    ])
    return instance, warnings


@transaction.atomic
def valider_ecritures(company, ids, user):
    qs = Ecriture.objects.select_for_update().filter(company=company, pk__in=ids, statut=Ecriture.BROUILLARD)
    done = []
    for e in qs.select_related("fiscal_year"):
        if e.fiscal_year.est_cloture:
            continue
        e.statut = Ecriture.VALIDEE
        e.validated_at = timezone.now()
        e.validated_by = user
        e.save(update_fields=["statut", "validated_at", "validated_by", "updated_at"])
        done.append(e)
    return done


@transaction.atomic
def extourner(ecriture, *, user, date, libelle=""):
    """Contre-passation d'une écriture validée : nouvelle écriture en brouillard aux montants inversés."""
    if ecriture.statut != Ecriture.VALIDEE:
        raise ValidationError({"detail": "Seule une écriture validée s'extourne ; un brouillard se modifie directement."})
    lignes = [{
        "compte": l.compte, "compte_auxiliaire": l.compte_auxiliaire, "libelle": l.libelle,
        "debit": l.credit, "credit": l.debit, "piece": "",
    } for l in ecriture.lignes.select_related("compte", "compte_auxiliaire")]
    return save_ecriture(
        company=ecriture.company, user=user, journal=ecriture.journal, date=date,
        numero_piece=f"EXT-{ecriture.numero_piece}"[:30], reference=ecriture.reference,
        libelle=libelle or f"Extourne de {ecriture.journal.code} {ecriture.numero_piece}",
        lignes=lignes, source=Ecriture.EXTOURNE, extourne_de=ecriture,
    )


def prochaine_piece(company, journal, fiscal_year):
    """Propose le numéro de pièce suivant à partir du dernier numéro du journal."""
    last = (Ecriture.objects.filter(company=company, journal=journal, fiscal_year=fiscal_year)
            .exclude(source=Ecriture.EXTOURNE).order_by("-created_at", "-id").first())
    if last is None:
        return f"{journal.code}{fiscal_year.date_fin:%y}0001"
    m = re.match(r"^(.*?)(\d+)$", last.numero_piece)
    if not m:
        return f"{last.numero_piece}-2"
    prefix, num = m.groups()
    return f"{prefix}{str(int(num) + 1).zfill(len(num))}"
