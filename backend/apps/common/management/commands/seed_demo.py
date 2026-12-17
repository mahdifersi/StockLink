import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.common.demo import DemoSeeder


class Command(BaseCommand):
    help = "Jeu de démonstration (développement uniquement). Relançable sans doublon."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Régénère et affiche les mots de passe des comptes de démonstration.",
        )
        parser.add_argument(
            "--accounts-file",
            help="Écrit aussi les comptes créés (email, mot de passe) dans ce fichier JSON (mode 600), "
            "pour les tests de bout en bout.",
        )

    def handle(self, *args, **opts):
        if settings.ENVIRONMENT == "production" or not settings.STOCKLINK.get("DEMO_ALLOWED"):
            raise CommandError("seed_demo est interdit hors développement (STOCKLINK_ENV=production).")
        seeder = DemoSeeder(reset_passwords=opts["reset_passwords"])
        with transaction.atomic():
            report = seeder.run()
        self.stdout.write(
            self.style.SUCCESS(
                "Jeu de démonstration prêt : " + ", ".join(f"{v} {k}" for k, v in report.counts.items())
            )
        )
        for s in report.skipped:
            self.stdout.write(f"Déjà présent, non recréé : {s}")
        if report.created_users:
            self.stdout.write(
                self.style.WARNING(
                    "\nComptes créés — mots de passe générés, affichés une seule fois (local uniquement, ne pas partager) :"
                )
            )
            for email, label, pw in report.created_users:
                self.stdout.write(f"  {email:<32} {pw:<20} {label}")
            if opts.get("accounts_file"):
                path = opts["accounts_file"]
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump({email: pw for email, _label, pw in report.created_users}, fh, indent=2)
                self.stdout.write(f"Comptes écrits dans {path}")
        else:
            self.stdout.write(
                "Aucun nouveau compte. Utilisez --reset-passwords pour régénérer les mots de passe de démo."
            )
