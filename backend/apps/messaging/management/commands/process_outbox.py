from django.core.management.base import BaseCommand

from apps.messaging import services


class Command(BaseCommand):
    help = "Process pending outbox events and send due emails (idempotent, safe to run concurrently)."

    def add_arguments(self, parser):
        parser.add_argument("--retry-failed", action="store_true", help="Re-queue FAILED emails first")

    def handle(self, *args, **opts):
        if opts["retry_failed"]:
            self.stdout.write(f"requeued={services.retry_failed()}")
        events = services.process_events()
        result = services.send_due_emails()
        self.stdout.write(f"events={events} sent={result['sent']} failed={result['failed']}")
