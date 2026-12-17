import smtplib
from unittest import mock

import pytest
from django.core import mail

from apps.messaging.models import EmailDelivery, Notification
from apps.messaging.services import process_events, retry_failed, send_due_emails
from apps.orders.models import Order
from tests import factories as f
from tests.helpers import confirm, quote

pytestmark = pytest.mark.django_db


def test_t19_email_down_then_restored(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    c.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": 10}, format="json")
    q = quote(c, [{"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(s["address"].id)}]).data
    with mock.patch("apps.messaging.services.send_mail", side_effect=smtplib.SMTPConnectError(421, "down")):
        assert confirm(c, q, f.key()).status_code == 201
        process_events()
        result = send_due_emails()
    assert result["failed"] >= 1 and Order.objects.count() == 1
    email = EmailDelivery.objects.get(recipient=s["a_owner"].email)
    assert email.status == "PENDING" and email.attempts == 1 and "SMTPConnectError" in email.last_error
    notif_count = Notification.objects.count()
    assert notif_count >= 1
    # processing again does not duplicate anything
    process_events()
    assert Notification.objects.count() == notif_count
    # SMTP restored, retry due
    EmailDelivery.objects.update(next_attempt_at="2000-01-01T00:00:00Z")
    send_due_emails()
    email.refresh_from_db()
    assert email.status == "SENT"
    assert len([m for m in mail.outbox if s["a_owner"].email in m.to]) == 1
    send_due_emails()
    assert len([m for m in mail.outbox if s["a_owner"].email in m.to]) == 1


def test_email_failures_journaled_then_requeued(scenario, settings):
    settings.STOCKLINK = {**settings.STOCKLINK, "OUTBOX_MAX_ATTEMPTS": 1}
    from apps.accounts.services import request_password_reset

    request_password_reset(scenario["buyer_user"].email)
    process_events()
    with mock.patch("apps.messaging.services.send_mail", side_effect=OSError("refused")):
        send_due_emails()
    e = EmailDelivery.objects.get()
    assert e.status == "FAILED"
    assert retry_failed() == 1
    send_due_emails()
    e.refresh_from_db()
    assert e.status == "SENT" and "token=" not in e.body  # sensitive content scrubbed after sending


def test_notifications_api_and_low_stock_alert_rearm(scenario):
    s = scenario
    from apps.inventory.models import InventoryBalance
    from apps.inventory.services import manual_adjustment

    s["offer_a"].low_stock_threshold = 20
    s["offer_a"].save()
    b = InventoryBalance.objects.get(offer=s["offer_a"])
    manual_adjustment(offer=s["offer_a"], actor=s["a_owner"], physical_delta=-85, reason="STORE_SALE", comment="vente",
                      expected_version=b.version, client_key="1")
    b.refresh_from_db()
    manual_adjustment(offer=s["offer_a"], actor=s["a_owner"], physical_delta=-1, reason="STORE_SALE", comment="vente",
                      expected_version=b.version, client_key="2")
    process_events()
    c = f.client_for(s["a_owner"], s["a"])
    data = c.get("/api/v1/notifications").data
    low = [n for n in data["results"] if n["kind"] == "LOW_STOCK"]
    assert len(low) == 1  # alerted once while below threshold
    b.refresh_from_db()
    manual_adjustment(offer=s["offer_a"], actor=s["a_owner"], physical_delta=50, reason="RECEIPT", comment="réassort",
                      expected_version=b.version, client_key="3")
    b.refresh_from_db()
    assert b.low_stock_alerted is False  # re-armed
    assert c.post("/api/v1/notifications/read-all").status_code == 204
    assert c.get("/api/v1/notifications").data["unread"] == 0
