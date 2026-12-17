from django.utils import timezone

from apps.orders.models import Incident


def item_data(i, amounts):
    d = {
        "id": i.id,
        "offer_id": str(i.offer_id),
        "sku": i.sku,
        "product_name_fr": i.product_name_fr,
        "product_name_ar": i.product_name_ar,
        "variant": i.variant,
        "sale_unit": i.sale_unit,
        "pieces_per_unit": i.pieces_per_unit,
        "qty": i.qty,
        "returned_qty": i.returned_qty,
    }
    if amounts:
        d.update(
            {
                "unit_price_millimes": i.unit_price_millimes,
                "tier_min_qty": i.tier_min_qty,
                "line_total_millimes": i.line_total_millimes,
            }
        )
    return d


def order_summary(o, side, amounts, actions=None):
    d = {
        "id": str(o.id),
        "reference": o.reference,
        "status": o.status,
        "payment_status": o.payment_status,
        "method": o.method,
        "buyer_name": o.buyer_name,
        "seller_name": o.seller_name,
        "buyer_id": str(o.buyer_id),
        "seller_id": str(o.seller_id),
        "submitted_at": o.submitted_at,
        "accept_deadline": o.accept_deadline,
        "overdue": o.status == "SUBMITTED" and o.accept_deadline <= timezone.now(),
        "ship_city": o.ship_city,
        "ship_governorate": o.ship_governorate,
        "version": o.version,
        "side": side,
    }
    if amounts:
        d.update(
            {
                "subtotal_millimes": o.subtotal_millimes,
                "promo_code": o.promo_code,
                "discount_millimes": o.discount_millimes,
                "fee_millimes": o.fee_millimes,
                "total_millimes": o.total_millimes,
            }
        )
    if actions is not None:
        d["next_actions"] = actions
    return d


def order_detail(o, side, amounts, actions, unread):
    d = order_summary(o, side, amounts, actions)
    d.update(
        {
            "recipient_name": o.recipient_name,
            "recipient_phone": o.recipient_phone,
            "ship_line": o.ship_line,
            "pickup_address": o.pickup_address,
            "lead_time_days": o.lead_time_days,
            "accepted_at": o.accepted_at,
            "shipped_at": o.shipped_at,
            "handed_over_at": o.handed_over_at,
            "completed_at": o.completed_at,
            "closed_reason": o.closed_reason,
            "checkout_group_id": str(o.checkout_group_id),
            "items": [item_data(i, amounts) for i in o.items.all()],
            "events": [
                {
                    "from_status": e.from_status,
                    "to_status": e.to_status,
                    "comment": e.comment,
                    "data": e.data,
                    "actor": e.actor.full_name if e.actor_id else "StockLink",
                    "created_at": e.created_at,
                }
                for e in o.events.select_related("actor").all()
            ],
            "payments": [
                {
                    "kind": p.kind,
                    "amount_millimes": p.amount_millimes,
                    "method": p.method,
                    "reference": p.reference,
                    "occurred_on": p.occurred_on,
                    "recorded_at": p.created_at,
                    "declared": True,
                }
                for p in o.payment_events.all()
            ]
            if amounts
            else [],
            "incidents": [incident_summary(i) for i in o.incidents.all()],
            "unread_messages": unread,
        }
    )
    return d


def incident_summary(i: Incident):
    return {
        "id": str(i.id),
        "kind": i.kind,
        "status": i.status,
        "created_at": i.created_at,
        "order_id": str(i.order_id),
        "version": i.version,
        "admin_intervention": i.admin_intervention,
    }
