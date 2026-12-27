from django.core.management.base import BaseCommand

from apps.chart.services import load_reference


class Command(BaseCommand):
    help = "Charge ou met à jour le référentiel général (plan comptable marocain CGNC)."

    def handle(self, *args, **options):
        created, updated = load_reference()
        self.stdout.write(self.style.SUCCESS(f"Référentiel : {created} comptes créés, {updated} mis à jour."))
