"""Stock ledger. Lock order (shared by all services): Order rows first, then
InventoryBalance rows sorted by offer_id. Every mutation writes one immutable
StockMovement identified by a unique event_key, which makes effects idempotent."""

from django.db import transaction

from apps.common.errors import conflict, invalid
from apps.inventory.models import InventoryBalance, StockMovement
from apps.messaging.models import enqueue


def lock_balances(offer_ids):
    ids = sorted({str(i) for i in offer_ids})
    balances = list(
        InventoryBalance.objects.select_for_update().filter(offer_id__in=ids).order_by("offer_id")
    )
    return {str(b.offer_id): b for b in balances}


def ensure_balance(offer):
    balance, _ = InventoryBalance.objects.get_or_create(offer=offer)
    return balance


def apply_movement(
    balance,
    *,
    physical_delta,
    reserved_delta,
    reason,
    event_key,
    actor=None,
    reference_type="",
    reference_id="",
    comment="",
):
    """Apply deltas to a balance already locked with select_for_update. Idempotent by event_key."""
    assert transaction.get_connection().in_atomic_block, "apply_movement requires a transaction"
    existing = StockMovement.objects.filter(event_key=event_key).first()
    if existing:
        return existing, False
    new_physical = balance.physical_qty + physical_delta
    new_reserved = balance.reserved_qty + reserved_delta
    if new_reserved < 0 or new_physical < new_reserved:
        raise conflict(
            "STOCK_BELOW_RESERVED",
            "Le stock physique ne peut pas descendre sous la quantité réservée.",
            {
                "physical_qty": balance.physical_qty,
                "reserved_qty": balance.reserved_qty,
                "minimum": balance.reserved_qty,
            },
        )
    offer = balance.offer
    previous_available = balance.available_qty
    balance.physical_qty = new_physical
    balance.reserved_qty = new_reserved
    balance.version += 1
    threshold = offer.low_stock_threshold
    available = balance.available_qty
    if threshold and available <= threshold and not balance.low_stock_alerted:
        balance.low_stock_alerted = True
        enqueue(
            "LOW_STOCK",
            f"low_stock:{offer.id}:{balance.version}",
            seller_id=str(offer.seller_id),
            offer_id=str(offer.id),
            sku=offer.sku,
            available=available,
            previous=previous_available,
        )
    elif balance.low_stock_alerted and available > threshold:
        balance.low_stock_alerted = False  # re-arm after restock
    balance.save()
    movement = StockMovement.objects.create(
        offer_id=balance.offer_id,
        physical_delta=physical_delta,
        reserved_delta=reserved_delta,
        physical_after=new_physical,
        reserved_after=new_reserved,
        reason=reason,
        event_key=event_key,
        actor=actor,
        reference_type=reference_type,
        reference_id=str(reference_id),
        comment=comment[:240],
    )
    return movement, True


# Tuple, not set: its order feeds API choices and must be stable (deterministic OpenAPI schema).
MANUAL_REASONS = (
    StockMovement.Reason.RECEIPT,
    StockMovement.Reason.STORE_SALE,
    StockMovement.Reason.ADJUSTMENT,
)


@transaction.atomic
def manual_adjustment(*, offer, actor, physical_delta, reason, comment, expected_version, client_key):
    if reason not in MANUAL_REASONS:
        raise invalid("INVALID_REASON", "Motif de mouvement invalide.")
    if not comment or not comment.strip():
        raise invalid("COMMENT_REQUIRED", "Un commentaire est obligatoire pour un mouvement manuel.")
    if physical_delta == 0:
        raise invalid("ZERO_DELTA", "La variation doit être non nulle.")
    if reason == StockMovement.Reason.RECEIPT and physical_delta < 0:
        raise invalid("INVALID_DELTA", "Une réception doit être positive.")
    if reason == StockMovement.Reason.STORE_SALE and physical_delta > 0:
        raise invalid("INVALID_DELTA", "Une vente en magasin doit être négative.")
    event_key = f"manual:{offer.id}:{client_key}"
    existing = StockMovement.objects.filter(event_key=event_key).first()
    balance = lock_balances([offer.id])[str(offer.id)]
    if existing:
        return balance, existing
    if balance.version != expected_version:
        raise conflict(
            "VERSION_CONFLICT",
            "Le stock a changé depuis votre lecture. Actualisez avant de réessayer.",
            {
                "current_version": balance.version,
                "physical_qty": balance.physical_qty,
                "reserved_qty": balance.reserved_qty,
            },
        )
    movement, _ = apply_movement(
        balance,
        physical_delta=physical_delta,
        reserved_delta=0,
        reason=reason,
        event_key=event_key,
        actor=actor,
        reference_type="manual",
        comment=comment.strip(),
    )
    return balance, movement


def reconcile(seller=None):
    """Compare balances to the sum of movements. Reports differences; never rewrites history."""
    from django.db.models import Sum

    qs = InventoryBalance.objects.select_related("offer")
    if seller is not None:
        qs = qs.filter(offer__seller=seller)
    sums = {
        row["offer_id"]: row
        for row in StockMovement.objects.filter(offer__in=qs.values("offer_id"))
        .values("offer_id")
        .annotate(p=Sum("physical_delta"), r=Sum("reserved_delta"))
    }
    report = []
    for b in qs:
        s = sums.get(b.offer_id, {"p": 0, "r": 0})
        if (s["p"] or 0) != b.physical_qty or (s["r"] or 0) != b.reserved_qty:
            report.append(
                {
                    "offer_id": str(b.offer_id),
                    "sku": b.offer.sku,
                    "balance_physical": b.physical_qty,
                    "ledger_physical": s["p"] or 0,
                    "balance_reserved": b.reserved_qty,
                    "ledger_reserved": s["r"] or 0,
                }
            )
    return report
