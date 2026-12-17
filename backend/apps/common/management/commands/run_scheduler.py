import logging
import os
import signal
import tempfile
import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import close_old_connections

log = logging.getLogger("stocklink.scheduler")


class Command(BaseCommand):
    help = "Periodic worker: order expiry, subscription expiry/reminders, outbox and emails. Safe to restart."

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=int, default=30)
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **opts):
        from apps.messaging import services as messaging
        from apps.orders.services import expire_due_orders
        from apps.subscriptions.services import expire_and_remind

        stop = {"flag": False}
        signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
        while not stop["flag"]:
            close_old_connections()
            for name, fn in (
                ("orders", expire_due_orders),
                ("subscriptions", expire_and_remind),
                ("outbox", messaging.process_events),
                ("emails", messaging.send_due_emails),
            ):
                try:
                    result = fn()
                    if result:
                        log.info(f"{name}: {result}")
                except Exception:
                    log.exception(f"scheduler task {name} failed")
            # Liveness signal for the container healthcheck / supervision (mtime of this file).
            Path(os.environ.get("SCHEDULER_HEARTBEAT", Path(tempfile.gettempdir()) / "stocklink-scheduler.heartbeat")).touch()
            if opts["once"]:
                break
            time.sleep(opts["interval"])
