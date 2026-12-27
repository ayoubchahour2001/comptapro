from rest_framework import serializers

from apps.accounts.models import User
from apps.core.permissions import PERMISSIONS, ROLES, permissions_for_membership

from .models import Company, Membership


class CompanySerializer(serializers.ModelSerializer):
    # Options de création uniquement
    initialiser_plan = serializers.BooleanField(write_only=True, required=False, default=True)
    premier_exercice = serializers.IntegerField(write_only=True, required=False, allow_null=True,
                                                min_value=1990, max_value=2100)

    class Meta:
        model = Company
        fields = [
            "id", "raison_sociale", "nom_commercial", "forme_juridique", "capital", "activite",
            "ice", "identifiant_fiscal", "registre_commerce", "taxe_professionnelle", "cnss",
            "adresse", "ville", "code_postal", "pays", "telephone", "email",
            "devise", "mois_debut_exercice", "longueur_comptes", "assujetti_tva", "regime_tva",
            "is_active", "created_at", "updated_at", "initialiser_plan", "premier_exercice",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate_longueur_comptes(self, value):
        if value and not 4 <= value <= 12:
            raise serializers.ValidationError("Choisir 0 (libre) ou une longueur entre 4 et 12.")
        return value

    def validate_devise(self, value):
        return value.upper()

    def validate_identifiant_fiscal(self, value):
        v = (value or "").strip().replace(" ", "")
        if not v:
            raise serializers.ValidationError("L'identifiant fiscal (IF) est obligatoire : il figure en tête de la liasse "
                                              "et des déclarations.")
        if not v.isdigit() or len(v) > 15:
            raise serializers.ValidationError("L'IF ne contient que des chiffres (15 au plus).")
        return v

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None and not attrs.get("identifiant_fiscal"):
            raise serializers.ValidationError({"identifiant_fiscal": "L'identifiant fiscal (IF) est obligatoire."})
        return attrs


class MembershipSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    user_is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    role_label = serializers.SerializerMethodField()
    effective_permissions = serializers.SerializerMethodField()
    user_id = serializers.PrimaryKeyRelatedField(
        source="user", queryset=User.objects.filter(is_active=True), write_only=True, required=False,
    )

    class Meta:
        model = Membership
        fields = [
            "id", "user_id", "username", "full_name", "email", "user_is_active", "role", "role_label",
            "extra_permissions", "revoked_permissions", "effective_permissions", "is_active", "created_at",
        ]
        read_only_fields = ["created_at"]

    def get_role_label(self, obj):
        return ROLES.get(obj.role, obj.role)

    def get_effective_permissions(self, obj):
        return sorted(permissions_for_membership(obj))

    def _check_perm_list(self, value):
        unknown = [p for p in value if p not in PERMISSIONS]
        if unknown:
            raise serializers.ValidationError(f"Permissions inconnues : {', '.join(unknown)}")
        return sorted(set(value))

    validate_extra_permissions = _check_perm_list
    validate_revoked_permissions = _check_perm_list

    def validate(self, attrs):
        if self.instance is None and "user" not in attrs:
            raise serializers.ValidationError({"user_id": "Utilisateur obligatoire."})
        if self.instance is not None and "user" in attrs and attrs["user"] != self.instance.user:
            raise serializers.ValidationError({"user_id": "L'utilisateur d'une affectation ne peut pas changer."})
        company = self.context["company"]
        if self.instance is None and Membership.objects.filter(company=company, user=attrs["user"]).exists():
            raise serializers.ValidationError({"user_id": "Cet utilisateur est déjà affecté à la société."})
        return attrs
