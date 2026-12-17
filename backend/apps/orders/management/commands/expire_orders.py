from django.core.management.base import BaseCommand

from apps.orders.services import expire_due_orders


class Command(BaseCommand):
    help = "Expire SUBMITTED orders past their acceptance deadline (idempotent, batched, SKIP LOCKED)."

    def handle(self, *args, **opts):
        self.stdout.write(f"expired={expire_due_orders()}")
