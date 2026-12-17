"""Outbox processing: in-app notifications + emails, deduplicated per (event, recipient).

Email failures never affect business data: they are retried with backoff, then journaled as FAILED
and can be re-queued with `retry_failed_emails`.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.messaging.models import EmailDelivery, Notification, OutboxEvent
from apps.organizations.models import Membership

log = logging.getLogger("stocklink.outbox")

FRONT = settings.FRONTEND_URL


def members(org_id, perms=None, roles=None):
    from apps.common.context import PERMISSIONS
    from apps.organizations.models import Organization

    qs = Membership.objects.select_related("user", "organization").filter(
        organization_id=org_id, status=Membership.Status.ACTIVE, user__is_active=True
    )
    out = []
    for m in qs:
        if roles and m.role not in roles:
            continue
        if perms:
            granted = PERMISSIONS.get((m.organization.kind, m.role), set())
            if not set(perms) & granted:
                continue
        out.append(m.user)
    _ = Organization
    return out


def admins():
    return list(User.objects.filter(is_platform_admin=True, is_active=True))


STATUS_LABELS = {
    "ACCEPTED": "acceptée",
    "REJECTED": "refusée",
    "CANCELLED": "annulée",
    "EXPIRED": "expirée",
    "PREPARING": "en préparation",
    "SHIPPED": "expédiée",
    "READY_FOR_PICKUP": "prête au retrait",
    "DELIVERED": "livrée",
    "COLLECTED": "retirée",
    "COMPLETED": "clôturée",
}
BUYER_EMAIL_STATUSES = {"ACCEPTED", "REJECTED", "SHIPPED", "READY_FOR_PICKUP", "CANCELLED", "EXPIRED"}


def plan(event):
    """Return (org_id or None, [(user, link, email_subject or None, email_body)])."""
    from apps.orders.models import Order

    p = event.payload
    t = event.event_type
    targets = []
    org_id = None
    if t in ("VERIFY_EMAIL", "RESET_PASSWORD"):
        user = User.objects.filter(pk=p["user_id"]).first()
        if user:
            subject = (
                "Vérifiez votre adresse email" if t == "VERIFY_EMAIL" else "Réinitialisation du mot de passe"
            )
            body = f"Bonjour,\n\nOuvrez ce lien pour continuer : {p['link']}\n\nCe lien expire et ne peut servir qu'une fois.\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.\n"
            targets.append((None, user.email, "", subject, body, False))
        return None, targets
    if t == "INVITATION":
        body = f"Bonjour,\n\nVous êtes invité(e) à rejoindre {p['organization_name']} sur StockLink : {p['link']}\n"
        return None, [(None, p["email"], "", f"Invitation à rejoindre {p['organization_name']}", body, False)]
    if t == "ORG_SUBMITTED":
        for u in admins():
            targets.append(
                (
                    u,
                    u.email,
                    "/platform/reviews",
                    "Nouveau dossier à examiner",
                    f"Un dossier est à examiner : {FRONT}/platform/reviews\n",
                    True,
                )
            )
        return None, targets
    if t == "ORG_REVIEWED":
        org_id = p["organization_id"]
        label = {"APPROVE": "approuvé", "REJECT": "refusé", "SUSPEND": "suspendu", "REINSTATE": "réactivé"}[
            p["decision"]
        ]
        reason = f"\nMotif : {p['public_reason']}\n" if p.get("public_reason") else ""
        for u in members(org_id, roles={"OWNER"}):
            targets.append(
                (
                    u,
                    u.email,
                    "/",
                    f"Votre dossier StockLink a été {label}",
                    f"Votre entreprise a été {label}.{reason}\n{FRONT}\n",
                    True,
                )
            )
        return org_id, targets
    if t.startswith("ORDER_") or t.startswith("INCIDENT") or t == "CANCELLATION_REQUESTED":
        order = Order.objects.filter(pk=p["order_id"]).first()
        if not order:
            return None, []
        ref = order.reference
        if t == "ORDER_SUBMITTED":
            for u in members(order.seller_id, perms={"orders.view"}):
                email = (
                    u.email
                    if Membership.objects.filter(
                        user=u, organization_id=order.seller_id, role__in=["OWNER", "SALES"]
                    ).exists()
                    else None
                )
                targets.append(
                    (
                        u,
                        email,
                        f"/sell/orders/{order.id}",
                        f"Nouvelle commande {ref}",
                        f"Nouvelle commande {ref} de {order.buyer_name}. À accepter avant le {timezone.localtime(order.accept_deadline):%d/%m/%Y %H:%M}.\n{FRONT}/sell/orders/{order.id}\n",
                        True,
                    )
                )
            return order.seller_id, targets
        if t == "ORDER_STATUS":
            status = p["status"]
            label = STATUS_LABELS.get(status, status)
            if status in ("COMPLETED",) or (status == "CANCELLED" and p.get("previous") == "SUBMITTED"):
                for u in members(order.seller_id, perms={"orders.view"}):
                    targets.append((u, None, f"/sell/orders/{order.id}", f"Commande {ref} {label}", "", True))
                return order.seller_id, targets
            for u in members(order.buyer_id, perms={"buy.view"}):
                email = u.email if status in BUYER_EMAIL_STATUSES else None
                targets.append(
                    (
                        u,
                        email,
                        f"/buy/orders/{order.id}",
                        f"Commande {ref} {label}",
                        f"Votre commande {ref} chez {order.seller_name} est {label}.\n{FRONT}/buy/orders/{order.id}\n",
                        True,
                    )
                )
            return order.buyer_id, targets
        if t in ("ORDER_MESSAGE", "CANCELLATION_REQUESTED"):
            author_org = p.get("author_org")
            sides = [(order.buyer_id, "/buy/orders/"), (order.seller_id, "/sell/orders/")]
            for org, prefix in sides:
                if t == "ORDER_MESSAGE" and str(org) == author_org:
                    continue
                if t == "CANCELLATION_REQUESTED" and org == order.buyer_id:
                    continue
                for u in members(org, perms={"messages"}):
                    title = (
                        f"Demande d'annulation — {ref}"
                        if t == "CANCELLATION_REQUESTED"
                        else f"Nouveau message — {ref}"
                    )
                    targets.append((u, None, f"{prefix}{order.id}", title, "", True))
            return None, targets
        if t.startswith("INCIDENT"):
            link_b, link_s = f"/buy/orders/{order.id}", f"/sell/orders/{order.id}"
            for u in members(order.seller_id, perms={"incidents.handle", "returns.receive"}):
                email = u.email if t == "INCIDENT_OPENED" else None
                targets.append(
                    (
                        u,
                        email,
                        link_s,
                        f"Incident — {ref}",
                        f"Un incident a été ouvert sur la commande {ref}.\n{FRONT}{link_s}\n",
                        True,
                    )
                )
            if t != "INCIDENT_OPENED":
                for u in members(order.buyer_id, perms={"buy.incident"}):
                    targets.append((u, None, link_b, f"Incident mis à jour — {ref}", "", True))
            else:
                for u in admins():
                    targets.append((u, None, "/platform/incidents", f"Incident ouvert — {ref}", "", True))
            return None, targets
    if t == "LOW_STOCK":
        for u in members(p["seller_id"], perms={"stock.view"}):
            targets.append(
                (
                    u,
                    None,
                    "/sell/stock?low_stock=1",
                    f"Stock bas : {p['sku']} ({p['available']} disponibles)",
                    "",
                    True,
                )
            )
        return p["seller_id"], targets
    if t == "PLAN_REQUESTED":
        for u in admins():
            targets.append(
                (
                    u,
                    u.email,
                    "/platform/subscriptions",
                    f"Demande de formule : {p['plan']}",
                    f"Nouvelle demande de formule.\n{FRONT}/platform/subscriptions\n",
                    True,
                )
            )
        return None, targets
    if t in ("PLAN_ACTIVATED", "SUBSCRIPTION_REMINDER", "SUBSCRIPTION_EXPIRED"):
        org_id = p["organization_id"]
        if t == "PLAN_ACTIVATED":
            title, body = f"Formule {p['plan']} activée", f"Votre formule {p['plan']} est active.\n"
        elif t == "SUBSCRIPTION_REMINDER":
            title = f"Votre abonnement expire dans {p['days']} jour(s)"
            body = f"{title}. Demandez un renouvellement depuis {FRONT}/sell/plan\n"
        else:
            title, body = (
                "Votre abonnement a expiré",
                f"Vos offres ne sont plus visibles. Renouvelez depuis {FRONT}/sell/plan\n",
            )
        for u in members(org_id, roles={"OWNER"}):
            targets.append((u, u.email, "/sell/plan", title, body, True))
        return org_id, targets
    return None, []


def process_events(batch=100):
    done = 0
    with transaction.atomic():
        events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(status=OutboxEvent.Status.PENDING)
            .order_by("id")[:batch]
        )
        for event in events:
            org_id, targets = plan(event)
            for user, email, link, title, body, inapp in targets:
                if inapp and user is not None:
                    try:
                        with transaction.atomic():
                            Notification.objects.get_or_create(
                                event=event,
                                user=user,
                                defaults={
                                    "organization_id": org_id,
                                    "kind": event.event_type,
                                    "data": {"title": title},
                                    "link": link,
                                },
                            )
                    except IntegrityError:
                        pass
                if email:
                    EmailDelivery.objects.get_or_create(
                        event=event,
                        recipient=email,
                        defaults={"subject": title, "body": body or title, "next_attempt_at": timezone.now()},
                    )
            if event.payload.get("sensitive"):
                event.payload = {k: v for k, v in event.payload.items() if k != "link"}
            event.status = OutboxEvent.Status.DONE
            event.processed_at = timezone.now()
            event.save(update_fields=["status", "processed_at", "payload"])
            done += 1
    return done


def send_due_emails(batch=50, now=None):
    now = now or timezone.now()
    sent = failed = 0
    max_attempts = settings.STOCKLINK["OUTBOX_MAX_ATTEMPTS"]
    with transaction.atomic():
        emails = list(
            EmailDelivery.objects.select_for_update(skip_locked=True)
            .select_related("event")
            .filter(status=EmailDelivery.Status.PENDING, next_attempt_at__lte=now)
            .order_by("id")[:batch]
        )
        for e in emails:
            e.attempts += 1
            try:
                send_mail(e.subject, e.body, settings.DEFAULT_FROM_EMAIL, [e.recipient], fail_silently=False)
            except Exception as exc:  # SMTP down, timeout… — journal and back off, never raise
                e.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                if e.attempts >= max_attempts:
                    e.status = EmailDelivery.Status.FAILED
                else:
                    e.next_attempt_at = now + timedelta(minutes=2**e.attempts)
                failed += 1
                log.warning("email delivery failed", extra={"status": e.status})
            else:
                e.status = EmailDelivery.Status.SENT
                e.sent_at = timezone.now()
                e.last_error = ""
                if e.event.event_type in ("VERIFY_EMAIL", "RESET_PASSWORD", "INVITATION"):
                    e.body = "[contenu sensible effacé après envoi]"
                sent += 1
            e.save()
    return {"sent": sent, "failed": failed}


def retry_failed(now=None):
    now = now or timezone.now()
    return EmailDelivery.objects.filter(status=EmailDelivery.Status.FAILED).update(
        status=EmailDelivery.Status.PENDING, attempts=0, next_attempt_at=now
    )
