from django.db import transaction

from .data.cgnc import COLLECTIFS, COMPTES, LETTRABLES
from .models import Account, ReferenceAccount


def load_reference():
    """Charge / met à jour le référentiel CGNC. Retourne (créés, mis à jour)."""
    created = updated = 0
    for numero, libelle in COMPTES:
        defaults = {
            "libelle": libelle,
            "classe": numero[0],
            "est_imputable": len(numero) >= 4,
            "type_collectif": COLLECTIFS.get(numero, ""),
            "lettrable": numero in LETTRABLES,
        }
        _, was_created = ReferenceAccount.objects.update_or_create(numero=numero, defaults=defaults)
        created += was_created
        updated += not was_created
    return created, updated


def pad_numero(numero, longueur):
    if longueur and len(numero) < longueur:
        return numero.ljust(longueur, "0")
    return numero


@transaction.atomic
def init_chart_from_reference(company, classes=None):
    """
    Copie les comptes imputables du référentiel dans le plan de la société.
    Les numéros sont complétés par des zéros si la société impose une longueur.
    Les comptes déjà présents ne sont pas modifiés. Retourne le nombre de comptes créés.
    """
    refs = ReferenceAccount.objects.filter(est_imputable=True)
    if classes:
        refs = refs.filter(classe__in=classes)
    existing = set(Account.objects.filter(company=company).values_list("numero", flat=True))
    to_create = []
    for ref in refs:
        numero = pad_numero(ref.numero, company.longueur_comptes)
        if company.longueur_comptes and len(numero) > company.longueur_comptes:
            continue
        if numero in existing:
            continue
        existing.add(numero)
        to_create.append(Account(
            company=company, numero=numero, libelle=ref.libelle, type_compte=Account.GENERAL,
            classe=ref.classe, type_collectif=ref.type_collectif, reference=ref, lettrable=ref.lettrable,
        ))
    Account.objects.bulk_create(to_create)
    return len(to_create)
