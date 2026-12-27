from rest_framework import mixins, serializers, viewsets

from apps.core.mixins import CompanyScopedMixin

from .models import AuditLog

ACTION_LABELS = {
    "connexion": "Connexion",
    "connexion_echec": "Échec de connexion",
    "deconnexion": "Déconnexion",
    "mot_de_passe": "Changement de mot de passe",
    "societe.creation": "Création de société",
    "societe.modification": "Modification de société",
    "membre.ajout": "Ajout d'un utilisateur à la société",
    "membre.modification": "Modification des droits",
    "membre.retrait": "Retrait d'un utilisateur",
    "exercice.creation": "Création d'exercice",
    "exercice.modification": "Modification d'exercice",
    "exercice.cloture": "Clôture d'exercice",
    "exercice.reouverture": "Réouverture d'exercice",
    "compte.creation": "Création de compte",
    "compte.modification": "Modification de compte",
    "compte.desactivation": "Désactivation de compte",
    "compte.reactivation": "Réactivation de compte",
    "plan.initialisation": "Initialisation du plan comptable",
}


class AuditLogSerializer(serializers.ModelSerializer):
    action_label = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = [
            "id", "created_at", "username", "action", "action_label", "object_type",
            "object_id", "object_repr", "old_values", "new_values", "reason", "ip_address",
        ]

    def get_action_label(self, obj):
        return ACTION_LABELS.get(obj.action, obj.action)


class AuditLogViewSet(CompanyScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                      viewsets.GenericViewSet):
    """Historique des opérations de la société active (lecture seule)."""

    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_map = {"*": "historique.consulter"}

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("action"):
            qs = qs.filter(action__startswith=p["action"])
        if p.get("user"):
            qs = qs.filter(username__icontains=p["user"])
        if p.get("date_debut"):
            qs = qs.filter(created_at__date__gte=p["date_debut"])
        if p.get("date_fin"):
            qs = qs.filter(created_at__date__lte=p["date_fin"])
        if p.get("q"):
            qs = qs.filter(object_repr__icontains=p["q"])
        return qs
