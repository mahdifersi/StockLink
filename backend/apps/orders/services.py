"""Central order state machine. Every status change goes through `transition`.

Lock order: Order row (select_for_update) → InventoryBalance rows sorted by offer_id.
Stock effects are keyed per order (`order:<id>:release:<offer>` / `order:<id>:out:<offer>`), so a
repeated or concurrent action can never apply twice.
"""

from dataclasses import dataclass
from datetime import date, datetime

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.audit.models import audit
from apps.common.errors import BusinessError, conflict, forbidden, invalid, not_found
from apps.inventory.models import StockMovement
from apps.inventory.services import apply_movement, lock_balances
from apps.messaging.models import Message, enqueue
from apps.orders.models import (
    Incident,
    IncidentLine,
    IncidentMessage,
    Order,
    OrderEvent,
    OrderItem,
    PaymentEvent,
    ReturnReceipt,
)

S = Order.Status
BUYER, SELLER, SYSTEM, ADMIN = "BUYER", "SELLER", "SYSTEM", "ADMIN"
PRE_SHIPMENT = {S.SUBMITTED, S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP}
AFTER_OUT = {S.SHIPPED, S.DELIVERED, S.COLLECTED, S.COMPLETED}
OPEN_INCIDENT = {Incident.Status.OPEN, Incident.Status.IN_REVIEW}


@dataclass(frozen=True)
class Action:
    name: str
    sources: frozenset
    target: str
    side: str
    perm: str | None
    reason_required: bool = False
    method: str | None = None
    stock: str | None = None  # "release" | "out"
    confirm: bool = False  # UI must show a confirmation summary


ACTIONS = {
    a.name: a
    for a in [
        Action("accept", frozenset({S.SUBMITTED}), S.ACCEPTED, SELLER, "orders.process"),
        Action(
            "reject",
            frozenset({S.SUBMITTED}),
            S.REJECTED,
            SELLER,
            "orders.process",
            True,
            stock="release",
            confirm=True,
        ),
        Action(
            "cancel",
            frozenset({S.SUBMITTED}),
            S.CANCELLED,
            BUYER,
            "buy.cancel",
            stock="release",
            confirm=True,
        ),
        Action("expire", frozenset({S.SUBMITTED}), S.EXPIRED, SYSTEM, None, stock="release"),
        Action("prepare", frozenset({S.ACCEPTED}), S.PREPARING, SELLER, "orders.prepare"),
        Action(
            "seller_cancel",
            frozenset({S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP}),
            S.CANCELLED,
            SELLER,
            "orders.cancel",
            True,
            stock="release",
            confirm=True,
        ),
        Action(
            "ship",
            frozenset({S.PREPARING}),
            S.SHIPPED,
            SELLER,
            "orders.prepare",
            method="DELIVERY",
            stock="out",
            confirm=True,
        ),
        Action(
            "ready_for_pickup",
            frozenset({S.PREPARING}),
            S.READY_FOR_PICKUP,
            SELLER,
            "orders.prepare",
            method="PICKUP",
        ),
        Action(
            "collect",
            frozenset({S.READY_FOR_PICKUP}),
            S.COLLECTED,
            SELLER,
            "orders.handover",
            method="PICKUP",
            stock="out",
            confirm=True,
        ),
        Action(
            "deliver",
            frozenset({S.SHIPPED}),
            S.DELIVERED,
            SELLER,
            "orders.handover",
            method="DELIVERY",
            confirm=True,
        ),
        Action(
            "complete", frozenset({S.DELIVERED, S.COLLECTED}), S.COMPLETED, BUYER, "buy.receive", confirm=True
        ),
        # Audited platform intervention: delivery impossible after shipment (no automatic restock).
        Action("admin_delivery_failed", frozenset({S.SHIPPED}), S.CANCELLED, ADMIN, None, True),
    ]
}


def side_of(order, ctx):
    if ctx.organization is None:
        return None
    if order.buyer_id == ctx.organization.id:
        return BUYER
    if order.seller_id == ctx.organization.id:
        return SELLER
    return None


def scoped_order(order_id, ctx, *, lock=False):
    """Return the order only if the active organization is a party; else 404 (no existence leak)."""
    qs = Order.objects.all()
    if lock:
        qs = qs.select_for_update()
    order = qs.filter(pk=order_id).first()
    if not order or side_of(order, ctx) is None:
        raise not_found("Commande introuvable.")
    return order


def has_open_incident(order):
    return Incident.objects.filter(order=order, status__in=OPEN_INCIDENT).exists()


def allowed_actions(order, ctx):
    side = side_of(order, ctx)
    out = []
    for a in ACTIONS.values():
        if a.side != side or order.status not in a.sources:
            continue
        if a.method and order.method != a.method:
            continue
        if a.perm and not ctx.has(a.perm):
            continue
        if a.name == "accept" and order.accept_deadline <= timezone.now():
            continue
        if a.name == "complete" and has_open_incident(order):
            continue
        out.append(
            {"action": a.name, "target": a.target, "reason_required": a.reason_required, "confirm": a.confirm}
        )
    if (
        side == BUYER
        and order.status in {S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP}
        and ctx.has("buy.cancel")
    ):
        out.append(
            {"action": "request_cancellation", "target": None, "reason_required": True, "confirm": True}
        )
    if (
        side == SELLER
        and ctx.has("payments.record")
        and order.status in {S.DELIVERED, S.COLLECTED, S.COMPLETED}
    ):
        if order.payment_status == Order.PaymentStatus.UNPAID:
            out.append(
                {"action": "record_payment", "target": None, "reason_required": False, "confirm": True}
            )
        elif order.payment_status == Order.PaymentStatus.PAID:
            out.append({"action": "record_refund", "target": None, "reason_required": False, "confirm": True})
    if side == BUYER and ctx.has("buy.incident") and order.status in AFTER_OUT:
        out.append({"action": "open_incident", "target": None, "reason_required": True, "confirm": False})
    if (
        side == SELLER
        and ctx.has("returns.receive")
        and order.status in AFTER_OUT | {S.CANCELLED}
        and order.shipped_at
    ):
        out.append({"action": "receive_return", "target": None, "reason_required": False, "confirm": True})
    return out


def _stock_effect(order, kind, actor):
    items = list(order.items.all())
    balances = lock_balances([i.offer_id for i in items])
    for item in sorted(items, key=lambda i: str(i.offer_id)):
        b = balances[str(item.offer_id)]
        if kind == "release":
            apply_movement(
                b,
                physical_delta=0,
                reserved_delta=-item.qty,
                reason=StockMovement.Reason.ORDER_RELEASED,
                event_key=f"order:{order.id}:release:{item.offer_id}",
                actor=actor,
                reference_type="order",
                reference_id=order.id,
            )
        elif kind == "out":
            apply_movement(
                b,
                physical_delta=-item.qty,
                reserved_delta=-item.qty,
                reason=StockMovement.Reason.ORDER_SHIPPED,
                event_key=f"order:{order.id}:out:{item.offer_id}",
                actor=actor,
                reference_type="order",
                reference_id=order.id,
            )


def _parse_date(value, field):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise invalid("VALIDATION_ERROR", "Date invalide.", {"fields": {field: ["INVALID_DATE"]}})


@transaction.atomic
def transition(
    order_id, action_name, *, ctx=None, actor=None, version=None, reason="", delivered_on=None, system=False
):
    action = ACTIONS.get(action_name)
    if not action:
        raise invalid("UNKNOWN_ACTION", "Action inconnue.")
    if system:
        order = Order.objects.select_for_update().filter(pk=order_id).first()
        if not order:
            raise not_found()
        side = SYSTEM
    elif action.side == ADMIN:
        if not (actor and actor.is_platform_admin):
            raise forbidden()
        order = Order.objects.select_for_update().filter(pk=order_id).first()
        if not order:
            raise not_found()
        side = ADMIN
    else:
        order = scoped_order(order_id, ctx, lock=True)
        side = side_of(order, ctx)
        actor = ctx.user
    if action.side != side:
        raise forbidden("Cette action n'est pas disponible pour votre entreprise.", code="ACTION_NOT_ALLOWED")
    if action.perm and not ctx.has(action.perm):
        raise forbidden()
    if side in (BUYER, SELLER) and not ctx.can_operate:
        raise forbidden(
            "Votre entreprise n'est pas autorisée à effectuer cette action.", code="ORG_NOT_APPROVED"
        )
    if version is not None and int(version) != order.version:
        raise conflict(
            "VERSION_CONFLICT",
            "La commande a changé. Actualisez avant de continuer.",
            {"current_version": order.version, "status": order.status},
        )
    if order.status not in action.sources:
        raise conflict(
            "INVALID_TRANSITION",
            "Cette action n'est plus possible dans l'état actuel de la commande.",
            {"status": order.status, "action": action.name},
        )
    if action.method and order.method != action.method:
        raise conflict(
            "INVALID_TRANSITION", "Action incompatible avec le mode de remise.", {"method": order.method}
        )
    if action.reason_required and not (reason or "").strip():
        raise invalid("REASON_REQUIRED", "Un motif est obligatoire.", {"fields": {"reason": ["REQUIRED"]}})
    now = timezone.now()
    # Deadline is re-checked against the locked row: a late scheduler never lets a seller accept.
    if action.name == "accept" and order.accept_deadline <= now:
        raise conflict("ORDER_EXPIRED", "Le délai d'acceptation est dépassé.")
    if action.name == "expire" and order.accept_deadline > now:
        raise conflict("NOT_DUE", "La commande n'est pas échue.")
    if action.name == "complete" and has_open_incident(order):
        raise conflict("OPEN_INCIDENT", "Un incident est en cours sur cette commande.")
    data = {}
    if action.name == "deliver":
        d = _parse_date(delivered_on, "delivered_on") or timezone.localdate()
        if d > timezone.localdate() or (order.shipped_at and d < timezone.localtime(order.shipped_at).date()):
            raise invalid(
                "VALIDATION_ERROR",
                "Date de livraison invalide.",
                {"fields": {"delivered_on": ["OUT_OF_RANGE"]}},
            )
        data["delivered_on"] = d.isoformat()
        order.handed_over_at = (
            timezone.make_aware(datetime.combine(d, datetime.min.time()))
            if d != timezone.localdate()
            else now
        )
    if action.stock:
        _stock_effect(order, action.stock, actor)
    previous = order.status
    order.status = action.target
    order.version += 1
    if action.name == "accept":
        order.accepted_at = now
    elif action.name == "ship":
        order.shipped_at = now
    elif action.name == "collect":
        order.shipped_at = now
        order.handed_over_at = now
    elif action.name == "complete":
        order.completed_at = now
    if action.reason_required:
        order.closed_reason = reason.strip()
    order.save()
    OrderEvent.objects.create(
        order=order,
        from_status=previous,
        to_status=order.status,
        actor=actor,
        actor_organization=ctx.organization if ctx else None,
        comment=(reason or "").strip(),
        data=data,
    )
    if side == ADMIN:
        audit(
            actor,
            "ORDER_ADMIN_INTERVENTION",
            order,
            organization=order.seller,
            public_reason=reason,
            order_action=action.name,
        )
    enqueue(
        "ORDER_STATUS",
        f"order_status:{order.id}:{order.version}",
        order_id=str(order.id),
        status=order.status,
        previous=previous,
    )
    return order


def expire_due_orders(batch=100, now=None):
    """Periodic, idempotent, resumable in small batches; SKIP LOCKED avoids double processing."""
    now = now or timezone.now()
    processed = 0
    while True:
        with transaction.atomic():
            ids = list(
                Order.objects.select_for_update(skip_locked=True)
                .filter(status=S.SUBMITTED, accept_deadline__lte=now)
                .order_by("accept_deadline")
                .values_list("id", flat=True)[:batch]
            )
            for oid in ids:
                try:
                    with transaction.atomic():
                        transition(oid, "expire", system=True)
                        processed += 1
                except BusinessError:  # state changed concurrently (e.g. accepted just before) — skip
                    continue
        if len(ids) < batch:
            return processed


@transaction.atomic
def request_cancellation(order_id, ctx, reason):
    order = scoped_order(order_id, ctx, lock=True)
    if side_of(order, ctx) != BUYER or not ctx.has("buy.cancel"):
        raise forbidden()
    if order.status not in {S.ACCEPTED, S.PREPARING, S.READY_FOR_PICKUP}:
        raise conflict("INVALID_TRANSITION", "Demande impossible dans cet état.")
    if not (reason or "").strip():
        raise invalid("REASON_REQUIRED", "Un motif est obligatoire.")
    msg = Message.objects.create(
        order=order,
        author=ctx.user,
        author_organization=ctx.organization,
        body=f"[Demande d'annulation] {reason.strip()}"[:4000],
    )
    enqueue("CANCELLATION_REQUESTED", f"cancel_request:{msg.id}", order_id=str(order.id))
    return msg


# ---------------- Payments (declared, separate from logistics) ----------------


@transaction.atomic
def record_payment(order_id, ctx, *, kind, amount_millimes, method, occurred_on, reference="", version=None):
    order = scoped_order(order_id, ctx, lock=True)
    if side_of(order, ctx) != SELLER:
        raise forbidden()
    ctx.require("payments.record")
    if version is not None and int(version) != order.version:
        raise conflict(
            "VERSION_CONFLICT", "La commande a changé. Actualisez.", {"current_version": order.version}
        )
    if order.status not in {S.DELIVERED, S.COLLECTED, S.COMPLETED}:
        raise conflict("NOT_HANDED_OVER", "L'encaissement se déclare après remise ou livraison.")
    occurred = _parse_date(occurred_on, "occurred_on") or timezone.localdate()
    if occurred > timezone.localdate():
        raise invalid("VALIDATION_ERROR", "Date future.", {"fields": {"occurred_on": ["FUTURE"]}})
    if int(amount_millimes) != order.total_millimes:
        raise invalid(
            "AMOUNT_MISMATCH",
            "Le montant déclaré doit être égal au total de la commande.",
            {"expected_millimes": order.total_millimes},
        )
    if kind == PaymentEvent.Kind.PAYMENT:
        if order.payment_status != Order.PaymentStatus.UNPAID:
            raise conflict("ALREADY_PAID", "Un encaissement est déjà déclaré.")
        order.payment_status = Order.PaymentStatus.PAID
    elif kind == PaymentEvent.Kind.REFUND:
        if order.payment_status != Order.PaymentStatus.PAID:
            raise conflict("NOT_PAID", "Remboursement possible uniquement après encaissement.")
        paid = order.payment_events.filter(kind=PaymentEvent.Kind.PAYMENT).first()
        if paid and occurred < paid.occurred_on:
            raise invalid("VALIDATION_ERROR", "Le remboursement ne peut précéder l'encaissement.")
        order.payment_status = Order.PaymentStatus.REFUNDED
    else:
        raise invalid("VALIDATION_ERROR", "Type invalide.")
    event = PaymentEvent.objects.create(
        order=order,
        kind=kind,
        amount_millimes=order.total_millimes,
        method=method[:20],
        reference=(reference or "")[:80],
        occurred_on=occurred,
        recorded_by=ctx.user,
    )
    order.version += 1
    order.save()
    audit(ctx.user, f"PAYMENT_{kind}", order, organization=ctx.organization, amount=order.total_millimes)
    return event


# ---------------- Incidents and returns ----------------


@transaction.atomic
def open_incident(order_id, ctx, *, kind, description, lines):
    order = scoped_order(order_id, ctx, lock=True)
    if side_of(order, ctx) != BUYER:
        raise forbidden()
    ctx.require("buy.incident")
    if order.status not in AFTER_OUT:
        raise conflict(
            "INCIDENT_NOT_ALLOWED", "Un incident peut être ouvert après la sortie de la marchandise."
        )
    if kind not in Incident.Kind.values:
        raise invalid("VALIDATION_ERROR", "Type d'incident invalide.")
    if not (description or "").strip():
        raise invalid("VALIDATION_ERROR", "Décrivez le problème.", {"fields": {"description": ["REQUIRED"]}})
    items = {i.id: i for i in order.items.all()}
    clean = []
    for line in lines or []:
        try:
            item_id, qty = int(line["order_item_id"]), int(line["qty"])
        except (KeyError, TypeError, ValueError):
            raise invalid("VALIDATION_ERROR", "Ligne invalide.")
        item = items.get(item_id)
        if not item or qty < 1 or qty > item.qty:
            raise invalid("VALIDATION_ERROR", "Quantité d'incident invalide.", {"order_item_id": item_id})
        clean.append((item, qty))
    incident = Incident.objects.create(
        order=order, kind=kind, description=description.strip(), opened_by=ctx.user
    )
    for item, qty in clean:
        IncidentLine.objects.create(incident=incident, order_item=item, qty=qty)
    enqueue(
        "INCIDENT_OPENED",
        f"incident_opened:{incident.id}",
        order_id=str(order.id),
        incident_id=str(incident.id),
    )
    return incident


INCIDENT_FLOW = {
    "review": ({Incident.Status.OPEN}, Incident.Status.IN_REVIEW),
    "resolve": ({Incident.Status.OPEN, Incident.Status.IN_REVIEW}, Incident.Status.RESOLVED),
    "close": ({Incident.Status.RESOLVED}, Incident.Status.CLOSED),
    "admin_close": (
        {Incident.Status.OPEN, Incident.Status.IN_REVIEW, Incident.Status.RESOLVED},
        Incident.Status.CLOSED,
    ),
}


def scoped_incident(incident_id, ctx, user, lock=False):
    qs = Incident.objects.select_related("order")
    if lock:
        qs = qs.select_for_update()
    inc = qs.filter(pk=incident_id).first()
    if not inc:
        raise not_found()
    if user.is_platform_admin:
        return inc, ADMIN
    side = side_of(inc.order, ctx) if ctx else None
    if side is None:
        raise not_found()
    return inc, side


@transaction.atomic
def incident_action(incident_id, ctx, user, action, decision="", version=None):
    inc, side = scoped_incident(incident_id, ctx, user, lock=True)
    if action not in INCIDENT_FLOW:
        raise invalid("UNKNOWN_ACTION", "Action inconnue.")
    if version is not None and int(version) != inc.version:
        raise conflict(
            "VERSION_CONFLICT", "L'incident a changé. Actualisez.", {"current_version": inc.version}
        )
    sources, target = INCIDENT_FLOW[action]
    allowed = {
        "review": {SELLER, ADMIN},
        "resolve": {SELLER, ADMIN},
        "close": {BUYER, ADMIN},
        "admin_close": {ADMIN},
    }[action]
    if side not in allowed:
        raise forbidden()
    if side == SELLER:
        ctx.require("incidents.handle")
    if inc.status not in sources:
        raise conflict("INVALID_TRANSITION", "Action impossible dans l'état actuel.", {"status": inc.status})
    if action in ("resolve", "admin_close") and not decision.strip():
        raise invalid("REASON_REQUIRED", "Une décision motivée est obligatoire.")
    inc.status = target
    if decision.strip():
        inc.decision = decision.strip()
        inc.decided_by = user
    if side == ADMIN:
        inc.admin_intervention = True
        audit(user, f"INCIDENT_{action.upper()}", inc, organization=inc.order.seller, public_reason=decision)
    inc.version += 1
    inc.save()
    # A resolution never restocks automatically: only a seller ReturnReceipt does.
    enqueue(
        "INCIDENT_UPDATED",
        f"incident:{inc.id}:{inc.version}",
        order_id=str(inc.order_id),
        incident_id=str(inc.id),
        status=inc.status,
    )
    return inc


@transaction.atomic
def receive_return(
    order_id, ctx, *, order_item_id, qty_received, qty_resaleable, client_key, comment="", incident_id=None
):
    order = scoped_order(order_id, ctx, lock=True)
    if side_of(order, ctx) != SELLER:
        raise forbidden()
    ctx.require("returns.receive")
    existing = ReturnReceipt.objects.filter(client_key=f"{order.id}:{client_key}").first()
    if existing:
        return existing, False
    if not order.shipped_at:
        raise conflict("NOT_SHIPPED", "Aucune sortie de stock pour cette commande.")
    item = OrderItem.objects.select_for_update().filter(order=order, pk=order_item_id).first()
    if not item:
        raise not_found()
    qty_received, qty_resaleable = int(qty_received), int(qty_resaleable)
    if qty_received < 1 or qty_resaleable < 0 or qty_resaleable > qty_received:
        raise invalid("VALIDATION_ERROR", "Quantités invalides.")
    already = ReturnReceipt.objects.filter(order_item=item).aggregate(s=Sum("qty_received"))["s"] or 0
    if already + qty_received > item.qty:
        raise conflict(
            "RETURN_EXCEEDS_SHIPPED",
            "Le retour cumulé dépasse la quantité sortie.",
            {"shipped": item.qty, "already_returned": already, "max_returnable": item.qty - already},
        )
    incident = None
    if incident_id:
        incident = Incident.objects.filter(pk=incident_id, order=order).first()
        if not incident:
            raise not_found()
    receipt = ReturnReceipt.objects.create(
        order_item=item,
        incident=incident,
        qty_received=qty_received,
        qty_resaleable=qty_resaleable,
        comment=(comment or "")[:240],
        client_key=f"{order.id}:{client_key}",
        received_by=ctx.user,
    )
    item.returned_qty = already + qty_received
    item.save(update_fields=["returned_qty"])
    if qty_resaleable:
        balance = lock_balances([item.offer_id])[str(item.offer_id)]
        apply_movement(
            balance,
            physical_delta=qty_resaleable,
            reserved_delta=0,
            reason=StockMovement.Reason.RETURN_RESTOCK,
            event_key=f"return:{receipt.id}",
            actor=ctx.user,
            reference_type="order",
            reference_id=order.id,
            comment=comment or "",
        )
    audit(
        ctx.user,
        "RETURN_RECEIVED",
        receipt,
        organization=ctx.organization,
        received=qty_received,
        resaleable=qty_resaleable,
    )
    return receipt, True


def add_incident_message(incident_id, ctx, user, body):
    inc, side = scoped_incident(incident_id, ctx, user)
    if not (body or "").strip():
        raise invalid("VALIDATION_ERROR", "Message vide.")
    if side == SELLER:
        ctx.require("incidents.handle")
    msg = IncidentMessage.objects.create(
        incident=inc,
        author=user,
        author_organization=ctx.organization if side != ADMIN else None,
        body=body.strip()[:4000],
    )
    enqueue(
        "INCIDENT_MESSAGE", f"incident_message:{msg.id}", order_id=str(inc.order_id), incident_id=str(inc.id)
    )
    return msg


# ---------------- Reorder ----------------


def reorder_preview(order_id, ctx):
    from apps.catalog.models import SellerOffer
    from apps.catalog.serializers import terms_of
    from apps.checkout.services import offer_problems
    from apps.pricing.engine import applicable_unit_price, next_valid_quantity, quantity_error

    order = scoped_order(order_id, ctx)
    if side_of(order, ctx) != BUYER:
        raise forbidden()
    lines = []
    old_total = new_total = 0
    items = list(order.items.all())
    offers = {
        o.id: o
        for o in SellerOffer.objects.select_related("product", "seller", "balance")
        .prefetch_related("tiers")
        .filter(id__in=[i.offer_id for i in items])
    }
    for item in items:
        offer = offers[item.offer_id]
        problems = offer_problems(offer)
        qty = item.qty
        qty_note = None
        if not problems and quantity_error(qty, offer.min_qty, offer.step_qty):
            qty = next_valid_quantity(qty, offer.min_qty, offer.step_qty)
            qty_note = "QTY_ADJUSTED_TO_RULES"
        old_line = item.line_total_millimes
        row = {
            "order_item_id": item.id,
            "offer_id": str(offer.id),
            "sku": item.sku,
            "name_fr": item.product_name_fr,
            "name_ar": item.product_name_ar,
            "previous_qty": item.qty,
            "qty": qty,
            "qty_note": qty_note,
            "previous_unit_price_millimes": item.unit_price_millimes,
            "previous_line_total_millimes": old_line,
            "problems": problems,
        }
        if problems:
            row.update(
                {
                    "unit_price_millimes": None,
                    "line_total_millimes": None,
                    "difference_millimes": None,
                    "addable": False,
                }
            )
        else:
            unit, _ = applicable_unit_price(terms_of(offer), qty)
            available = offer.balance.available_qty
            row.update(
                {
                    "unit_price_millimes": unit,
                    "line_total_millimes": unit * qty,
                    "difference_millimes": unit * qty - old_line,
                    "available_qty": max(0, available),
                    "addable": available >= qty,
                }
            )
            if available < qty:
                row["problems"] = ["INSUFFICIENT_STOCK"]
            old_total += old_line
            new_total += unit * qty
        lines.append(row)
    return {
        "order_id": str(order.id),
        "reference": order.reference,
        "seller_name": order.seller_name,
        "lines": lines,
        "previous_goods_millimes": old_total,
        "new_goods_millimes": new_total,
        "difference_millimes": new_total - old_total,
    }


def reorder_apply(order_id, ctx, offer_ids=None):
    """Prepare the cart at current prices; never validates an order automatically."""
    from apps.checkout.services import set_line

    preview = reorder_preview(order_id, ctx)
    added, skipped = [], []
    for row in preview["lines"]:
        if offer_ids is not None and row["offer_id"] not in offer_ids:
            continue
        if not row["addable"]:
            skipped.append({"sku": row["sku"], "problems": row["problems"]})
            continue
        set_line(ctx.user, ctx.organization, row["offer_id"], row["qty"])
        added.append({"sku": row["sku"], "qty": row["qty"]})
    return {"added": added, "skipped": skipped, "preview": preview}
