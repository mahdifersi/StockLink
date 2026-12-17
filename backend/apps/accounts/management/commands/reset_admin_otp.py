from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.services import otp_reset


class Command(BaseCommand):
    help = "Réinitialise le second facteur d'un administrateur plateforme (appareil perdu). Action auditée."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, email, **opts):
        user = User.objects.filter(email=email.strip().lower(), is_platform_admin=True).first()
        if not user:
            raise CommandError("Aucun administrateur plateforme avec cet email.")
        otp_reset(user, actor_label="manage.py reset_admin_otp")
        self.stdout.write(
            self.style.SUCCESS(
                f"Second facteur réinitialisé pour {user.email} : nouvel enrôlement à la prochaine connexion."
            )
        )
