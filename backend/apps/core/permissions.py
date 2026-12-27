"""
Catalogue des permissions et profils (cahier des charges §22).

Chaque utilisateur possède, pour chaque société, un rôle (profil) qui donne
un ensemble de permissions par défaut. Ces permissions peuvent ensuite être
ajustées individuellement (ajouts / retraits) au niveau de l'affectation.

Le superutilisateur Django joue le rôle d'« Administrateur général » :
il dispose de toutes les permissions sur toutes les sociétés.

Les phases suivantes (journaux, saisie, import, lettrage, clôture…) ajouteront
leurs propres codes à ce catalogue.
"""
from rest_framework.permissions import BasePermission

PERMISSIONS = {
    # Société / paramètres
    "societe.consulter": "Consulter la fiche société",
    "societe.modifier": "Modifier les paramètres de la société",
    # Exercices
    "exercice.consulter": "Consulter les exercices",
    "exercice.creer": "Créer un exercice",
    "exercice.modifier": "Modifier un exercice ouvert",
    "exercice.cloturer": "Clôturer un exercice",
    "exercice.rouvrir": "Rouvrir un exercice clôturé (exceptionnel)",
    # Plan comptable
    "plan.consulter": "Consulter le plan comptable",
    "plan.creer": "Créer des comptes",
    "plan.modifier": "Modifier des comptes",
    "plan.desactiver": "Désactiver / réactiver des comptes",
    "plan.importer": "Initialiser le plan depuis le référentiel",
    "plan.supprimer": "Supprimer un compte jamais mouvementé",
    # Journaux et écritures
    "journal.gerer": "Créer et modifier les journaux",
    "ecriture.consulter": "Consulter les journaux et les écritures",
    "ecriture.saisir": "Saisir et modifier des écritures en brouillard",
    "ecriture.supprimer": "Supprimer des écritures en brouillard",
    "ecriture.valider": "Valider définitivement les écritures / extourner",
    "ecriture.importer": "Importer des écritures depuis Excel",
    "ecriture.exporter": "Exporter les écritures en Excel",
    # États
    "etats.consulter": "Consulter balance, grand livre, bilan et CPC",
    "liasse.saisir": "Compléter les tableaux de la liasse fiscale",
    "ecriture.lettrer": "Lettrer / rapprocher les écritures d'un compte",
    # TVA
    "tva.consulter": "Consulter les factures et les déclarations de TVA",
    "tva.saisir": "Saisir les factures d'achat / de vente et leurs règlements",
    "tva.declarer": "Valider les déclarations de TVA et passer l'écriture de liquidation",
    # Paie
    "paie.consulter": "Consulter les salariés et les états de paie",
    "paie.gerer": "Saisir les salariés et les états de paie mensuels",
    # Suivi
    "suivi.gerer": "Cocher les déclarations faites dans le suivi du dossier",
    # Utilisateurs et traçabilité
    "utilisateurs.gerer": "Gérer les utilisateurs et leurs droits sur la société",
    "historique.consulter": "Consulter l'historique des opérations",
}

ROLE_ADMIN_SOCIETE = "admin_societe"
ROLE_RESPONSABLE = "responsable"
ROLE_COMPTABLE = "comptable"
ROLE_CONSULTATION = "consultation"

ROLES = {
    ROLE_ADMIN_SOCIETE: "Administrateur de société",
    ROLE_RESPONSABLE: "Responsable comptable",
    ROLE_COMPTABLE: "Comptable",
    ROLE_CONSULTATION: "Consultation seule",
}

_VIEW = {"societe.consulter", "exercice.consulter", "plan.consulter", "ecriture.consulter", "etats.consulter",
         "tva.consulter"}

ROLE_PERMISSIONS = {
    ROLE_ADMIN_SOCIETE: set(PERMISSIONS),
    ROLE_RESPONSABLE: set(PERMISSIONS) - {"exercice.rouvrir", "utilisateurs.gerer"},
    ROLE_COMPTABLE: _VIEW | {"plan.creer", "plan.modifier", "plan.supprimer", "ecriture.saisir",
                             "ecriture.supprimer", "ecriture.importer", "ecriture.exporter", "liasse.saisir",
                             "tva.saisir", "ecriture.lettrer", "paie.consulter",
                             "paie.gerer", "suivi.gerer"},
    ROLE_CONSULTATION: set(_VIEW),
}


def get_membership(user, company):
    from apps.companies.models import Membership

    if not user or not user.is_authenticated or company is None:
        return None
    return (
        Membership.objects.filter(user=user, company=company, is_active=True)
        .only("id", "role", "extra_permissions", "revoked_permissions")
        .first()
    )


def permissions_for_membership(membership):
    perms = set(ROLE_PERMISSIONS.get(membership.role, set()))
    perms |= set(membership.extra_permissions or []) & set(PERMISSIONS)
    perms -= set(membership.revoked_permissions or [])
    return perms


def get_permissions(user, company):
    """Ensemble des codes de permission de l'utilisateur sur la société."""
    if not user or not user.is_authenticated or not user.is_active:
        return set()
    if user.is_superuser:
        return set(PERMISSIONS)
    membership = get_membership(user, company)
    if membership is None:
        return set()
    return permissions_for_membership(membership)


def has_perm(user, company, code):
    return code in get_permissions(user, company)


class IsGeneralAdmin(BasePermission):
    """Administrateur général (superutilisateur)."""

    message = "Action réservée à l'administrateur général."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


class HasCompanyPermission(BasePermission):
    """
    Vérifie côté serveur la permission requise par l'action sur la société active.
    La vue doit fournir `get_company()` et `permission_map` {action: code}.
    """

    message = "Vous n'avez pas les droits nécessaires pour cette opération."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        code = view.get_required_permission()
        if code is None:
            return True
        return has_perm(request.user, view.get_company(), code)
