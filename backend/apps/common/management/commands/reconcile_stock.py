from django.core.management.base import BaseCommand

from apps.inventory.services import reconcile


class Command(BaseCommand):
    help = "Report differences between InventoryBalance and the StockMovement ledger (read-only)."

    def handle(self, *args, **opts):
        report = reconcile()
        for row in report:
            self.stdout.write(str(row))
        self.stdout.write(f"discrepancies={len(report)}")
