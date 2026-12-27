from django.contrib import admin

from .models import Ecriture, Journal, LigneEcriture


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ("company", "code", "libelle", "type_journal", "est_actif")
    list_filter = ("company", "type_journal")


class LigneInline(admin.TabularInline):
    model = LigneEcriture
    extra = 0


@admin.register(Ecriture)
class EcritureAdmin(admin.ModelAdmin):
    list_display = ("company", "journal", "date", "numero_piece", "total", "statut")
    list_filter = ("company", "journal", "statut")
    inlines = [LigneInline]
