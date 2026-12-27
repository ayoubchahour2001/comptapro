import os

from django.core.management.base import BaseCommand

from apps.accounts.models import User


class Command(BaseCommand):
    help = ("Crée l'administrateur général à partir de ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_EMAIL "
            "s'il n'existe pas encore (utilisé au démarrage du conteneur).")

    def handle(self, *args, **options):
        username = os.environ.get("ADMIN_USERNAME")
        password = os.environ.get("ADMIN_PASSWORD")
        if not username or not password:
            self.stdout.write("ADMIN_USERNAME / ADMIN_PASSWORD non définis : aucun administrateur créé.")
            return
        if User.objects.filter(username=username).exists():
            self.stdout.write(f"L'administrateur « {username} » existe déjà.")
            return
        User.objects.create_superuser(
            username=username, password=password, email=os.environ.get("ADMIN_EMAIL", ""),
            must_change_password=True,
        )
        self.stdout.write(self.style.SUCCESS(f"Administrateur général « {username} » créé."))
