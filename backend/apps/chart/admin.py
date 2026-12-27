from django.contrib import admin

from .models import Account, ReferenceAccount


@admin.register(ReferenceAccount)
class ReferenceAccountAdmin(admin.ModelAdmin):
    list_display = ("numero", "libelle", "classe", "est_imputable", "type_collectif", "lettrable")
    list_filter = ("classe", "est_imputable")
    search_fields = ("numero", "libelle")


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("company", "numero", "libelle", "type_compte", "est_actif")
    list_filter = ("company", "type_compte", "classe", "est_actif")
    search_fields = ("numero", "libelle")
