from django.contrib import admin

from .models import Company, Membership


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("raison_sociale", "ice", "ville", "regime_tva", "is_active")
    search_fields = ("raison_sociale", "ice", "identifiant_fiscal")
    inlines = [MembershipInline]
