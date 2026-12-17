"""Indicators computed in the database. Periods are local dates (Africa/Tunis), inclusive."""

from datetime import date

from django.db.models import Count, Q, Sum

from apps.common.errors import invalid
from apps.orders.models import Order, PaymentEvent

HANDED_OVER = [Order.Status.DELIVERED, Order.Status.COLLECTED, Order.Status.COMPLETED]

DEFINITIONS = {
    "delivered_volume_millimes": "Somme des totaux (frais inclus) des commandes livrées ou retirées, y compris clôturées, "
    "selon la date de remise ; chaque commande comptée une fois.",
    "net_collected_millimes": "Encaissements déclarés moins remboursements déclarés, chacun selon sa propre date.",
    "orders_submitted": "Nombre de commandes passées sur la période (date de soumission).",
    "orders_submitted_millimes": "Montant total des commandes passées sur la période, quel que soit leur état final.",
    "saas_revenue_millimes": "Règlements d'abonnement enregistrés (reçus internes), selon la date de règlement. "
    "Distinct du volume de commandes.",
}


def parse_period(params):
    def d(key):
        v = params.get(key)
        if not v:
            return None
        try:
            return date.fromisoformat(v)
        except ValueError:
            raise invalid("VALIDATION_ERROR", "Date invalide.", {"fields": {key: ["INVALID_DATE"]}})

    start, end = d("from"), d("to")
    if start and end and start > end:
        raise invalid("VALIDATION_ERROR", "Période invalide.")
    return start, end


def _range(qs, field, start, end):
    if start:
        qs = qs.filter(**{f"{field}__gte": start})
    if end:
        qs = qs.filter(**{f"{field}__lte": end})
    return qs


def order_metrics(*, seller=None, buyer=None, start=None, end=None):
    base = Order.objects.all()
    if seller is not None:
        base = base.filter(seller=seller)
    if buyer is not None:
        base = base.filter(buyer=buyer)
    delivered = _range(
        base.filter(status__in=HANDED_OVER, handed_over_at__isnull=False), "handed_over_at__date", start, end
    )
    submitted = _range(base, "submitted_at__date", start, end)
    payments = _range(PaymentEvent.objects.filter(order__in=base), "occurred_on", start, end)
    pay = payments.aggregate(
        paid=Sum("amount_millimes", filter=Q(kind=PaymentEvent.Kind.PAYMENT)),
        refunded=Sum("amount_millimes", filter=Q(kind=PaymentEvent.Kind.REFUND)),
    )
    dv = delivered.aggregate(total=Sum("total_millimes"), n=Count("id"))
    sv = submitted.aggregate(total=Sum("total_millimes"), n=Count("id"))
    return {
        "delivered_volume_millimes": dv["total"] or 0,
        "delivered_orders": dv["n"],
        "payments_millimes": pay["paid"] or 0,
        "refunds_millimes": pay["refunded"] or 0,
        "net_collected_millimes": (pay["paid"] or 0) - (pay["refunded"] or 0),
        "orders_submitted": sv["n"],
        "orders_submitted_millimes": sv["total"] or 0,
    }


def saas_revenue(start=None, end=None):
    from apps.subscriptions.models import SubscriptionReceipt

    qs = _range(SubscriptionReceipt.objects.all(), "paid_at__date", start, end)
    return qs.aggregate(t=Sum("amount_millimes"))["t"] or 0
