from django.contrib import admin

from .models import FiscalPeriod, FiscalYear


class PeriodInline(admin.TabularInline):
    model = FiscalPeriod
    extra = 0
    readonly_fields = ("numero", "libelle", "date_debut", "date_fin", "est_verrouillee")
    can_delete = False


@admin.register(FiscalYear)
class FiscalYearAdmin(admin.ModelAdmin):
    list_display = ("company", "code", "date_debut", "date_fin", "statut")
    list_filter = ("company", "statut")
    readonly_fields = ("statut", "cloture_le", "cloture_par")
    inlines = [PeriodInline]
