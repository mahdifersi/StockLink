"""Cart, quote and transactional checkout.

Lock order: IdempotencyRecord → CheckoutQuote → Cart → InventoryBalance (sorted by offer_id).
"""

import hashlib
import json
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Prefetch
from django.utils import timezone

from apps.catalog.models import PriceTier, Product, SellerOffer
from apps.catalog.serializers import product_data, terms_of
from apps.checkout.models import Cart, CartLine, CheckoutGroup, CheckoutQuote
from apps.common.errors import BusinessError, conflict, invalid, not_found
from apps.inventory.models import StockMovement
from apps.inventory.services import apply_movement, lock_balances
from apps.messaging.models import enqueue
from apps.organizations.models import Address, DeliveryRule, Organization
from apps.pricing import promos
from apps.pricing.delivery import DELIVERY, PICKUP, resolve_delivery
from apps.pricing.engine import (
    applicable_unit_price,
    group_totals,
    next_tier,
    next_valid_quantity,
    per_piece_display,
    previous_valid_quantity,
    quantity_error,
)
from apps.pricing.models import PromoRedemption
from apps.subscriptions.services import seller_is_active


def get_cart(user, org, lock=False):
    cart, _ = Cart.objects.get_or_create(user=user, organization=org)
    if lock:
        cart = Cart.objects.select_for_update().get(pk=cart.pk)
    return cart


def _lines(cart):
    return list(
        CartLine.objects.filter(cart=cart)
        .select_related(
            "offer__product__brand", "offer__product__category", "offer__seller", "offer__balance"
        )
        .prefetch_related(Prefetch("offer__tiers", queryset=PriceTier.objects.order_by("min_qty")))
        .order_by("offer__seller_id", "added_at", "id")
    )


def offer_problems(offer):
    """Reasons an offer cannot currently be ordered (seller/offer side)."""
    problems = []
    if offer.archived_at:
        problems.append("OFFER_ARCHIVED")
    elif not offer.is_published:
        problems.append("OFFER_UNPUBLISHED")
    if offer.product.status != Product.Status.APPROVED:
        problems.append("PRODUCT_UNAVAILABLE")
    if not seller_is_active(offer.seller):
        problems.append("SELLER_UNAVAILABLE")
    return problems


def cart_seller_subtotals(user, org):
    cart = Cart.objects.filter(user=user, organization=org).first()
    if not cart:
        return {}
    out = {}
    for line in _lines(cart):
        unit, _ = applicable_unit_price(terms_of(line.offer), line.qty)
        key = str(line.offer.seller_id)
        out[key] = out.get(key, 0) + unit * line.qty
    return out


def line_payload(line):
    offer = line.offer
    terms = terms_of(offer)
    unit, tier_qty = applicable_unit_price(terms, line.qty)
    available = offer.balance.available_qty if hasattr(offer, "balance") else 0
    qerr = quantity_error(line.qty, offer.min_qty, offer.step_qty)
    problems = offer_problems(offer)
    if qerr:
        problems.append(qerr)
    if line.qty > available:
        problems.append("INSUFFICIENT_STOCK")
    nt = next_tier(terms, line.qty)
    return {
        "offer_id": str(offer.id),
        "offer_version": offer.version,
        "sku": offer.sku,
        "product": product_data(offer.product),
        "sale_unit": offer.sale_unit,
        "pieces_per_unit": offer.pieces_per_unit,
        "min_qty": offer.min_qty,
        "step_qty": offer.step_qty,
        "qty": line.qty,
        "pieces": line.qty * offer.pieces_per_unit,
        "unit_price_millimes": unit,
        "per_piece_millimes": per_piece_display(unit, offer.pieces_per_unit),
        "tier_min_qty": tier_qty,
        "next_tier": {"min_qty": nt.min_qty, "unit_price_millimes": nt.unit_price_millimes} if nt else None,
        "line_total_millimes": unit * line.qty,
        "seen_unit_price_millimes": line.seen_unit_price_millimes,
        "price_changed": line.seen_unit_price_millimes != unit,
        "available_qty": max(0, available),
        "max_orderable_qty": previous_valid_quantity(available, offer.min_qty, offer.step_qty),
        "next_valid_qty": next_valid_quantity(line.qty, offer.min_qty, offer.step_qty) if qerr else line.qty,
        "problems": problems,
    }


def _address_snapshot(addr):
    if not addr:
        return None
    return {
        "id": str(addr.id),
        "version": addr.version,
        "label": addr.label,
        "recipient_name": addr.recipient_name,
        "phone": addr.phone,
        "governorate": addr.governorate,
        "city": addr.city,
        "line": addr.line,
    }


def compute_groups(cart, org, selection=None, default_address=None):
    """Compute per-seller groups. `selection` maps seller_id → {method, address_id}.

    Returns (groups, lines_by_seller). Pure read; nothing reserved."""
    lines = _lines(cart)
    by_seller = {}
    for line in lines:
        by_seller.setdefault(str(line.offer.seller_id), []).append(line)
    sellers = {str(s.id): s for s in Organization.objects.filter(id__in=by_seller.keys())}
    rules = list(DeliveryRule.objects.filter(seller_id__in=by_seller.keys(), is_active=True))
    addresses = {str(a.id): a for a in Address.objects.filter(organization=org, archived_at__isnull=True)}
    groups = []
    for seller_id, seller_lines in by_seller.items():
        seller = sellers[seller_id]
        payloads = [line_payload(line) for line in seller_lines]
        subtotal = sum(p["line_total_millimes"] for p in payloads)
        sel = (selection or {}).get(seller_id) or {}
        method = sel.get("method") or (
            DELIVERY if (default_address or addresses) else (PICKUP if seller.pickup_enabled else DELIVERY)
        )
        address = None
        if method == DELIVERY:
            addr_id = sel.get("address_id")
            address = addresses.get(str(addr_id)) if addr_id else default_address
        seller_rules = [r for r in rules if str(r.seller_id) == seller_id]
        terms, derr = resolve_delivery(
            seller,
            method,
            address.governorate if address else None,
            address.city if address else "",
            rules=seller_rules,
        )
        # Promo first: minimum and free delivery apply to goods after discount (options included).
        promo = None
        if sel.get("promo_code"):
            promo = promos.evaluate(sel["promo_code"], seller_id=seller_id, buyer=org, subtotal=subtotal)
        discount = promo.discount_millimes if promo and not promo.error else 0
        options = {}
        for m in (DELIVERY, PICKUP):
            t, e = resolve_delivery(
                seller,
                m,
                address.governorate
                if address
                else (default_address.governorate if default_address else None),
                address.city if address else (default_address.city if default_address else ""),
                rules=seller_rules,
            )
            options[m] = (
                {
                    "available": True,
                    "fee_millimes": group_totals(subtotal, t, discount).fee_millimes,
                    "base_fee_millimes": t.fee_millimes if m == DELIVERY else 0,
                    "min_order_millimes": t.min_order_millimes,
                    "lead_time_days": t.lead_time_days,
                    "free_threshold_millimes": t.free_threshold_millimes,
                }
                if t
                else {"available": False, "error": e}
            )
        errors = []
        if derr:
            errors.append(derr)
        if promo and promo.error:
            errors.append(promo.error)
        totals = group_totals(subtotal, terms, discount) if terms else None
        if totals and not totals.meets_minimum:
            errors.append("BELOW_SELLER_MINIMUM")
        if any(p["problems"] for p in payloads):
            errors.append("LINE_PROBLEMS")
        groups.append(
            {
                "seller": {
                    "id": seller_id,
                    "name": str(seller),
                    "pickup_enabled": seller.pickup_enabled,
                    "pickup_address": seller.pickup_address if seller.pickup_enabled else "",
                },
                "method": method,
                "address": _address_snapshot(address),
                "pickup_address": seller.pickup_address if method == PICKUP else "",
                "lines": payloads,
                "subtotal_millimes": subtotal,
                "promo": promo.payload() if promo else None,
                "discount_millimes": discount,
                "min_order_millimes": totals.min_order_millimes if totals else None,
                "missing_millimes": totals.missing_millimes if totals else None,
                "fee_millimes": totals.fee_millimes if totals else None,
                "free_delivery_missing_millimes": totals.free_delivery_missing_millimes if totals else None,
                "total_millimes": totals.total_millimes if totals else None,
                "lead_time_days": terms.lead_time_days if terms else None,
                "options": options,
                "errors": errors,
                "can_checkout": not errors,
            }
        )
    groups.sort(key=lambda g: g["seller"]["name"])
    return groups


def cart_payload(user, org, address_id=None):
    cart = get_cart(user, org)
    default_address = None
    if address_id:
        default_address = Address.objects.filter(
            organization=org, pk=address_id, archived_at__isnull=True
        ).first()
        if not default_address:
            raise not_found("Adresse introuvable.")
    else:
        default_address = Address.objects.filter(
            organization=org, archived_at__isnull=True, is_default=True
        ).first()
    groups = compute_groups(cart, org, default_address=default_address)
    return {
        "version": cart.version,
        "address": _address_snapshot(default_address),
        "groups": groups,
        "line_count": sum(len(g["lines"]) for g in groups),
    }


@transaction.atomic
def set_line(user, org, offer_id, qty):
    cart = get_cart(user, org, lock=True)
    offer = (
        SellerOffer.objects.select_related("product", "seller", "balance")
        .prefetch_related("tiers")
        .filter(pk=offer_id)
        .first()
    )
    if not offer:
        raise not_found("Offre introuvable.")
    problems = offer_problems(offer)
    existing = CartLine.objects.filter(cart=cart, offer=offer).first()
    if problems and not existing:
        raise conflict("OFFER_UNAVAILABLE", "Cette offre n'est plus disponible.", {"problems": problems})
    if problems:
        raise conflict(
            "OFFER_UNAVAILABLE",
            "Cette offre n'est plus disponible : retirez-la du panier.",
            {"problems": problems},
        )
    qerr = quantity_error(qty, offer.min_qty, offer.step_qty)
    if qerr:
        raise invalid(
            qerr,
            f"Quantité invalide : minimum {offer.min_qty}, par pas de {offer.step_qty}.",
            {
                "requested": qty,
                "min_qty": offer.min_qty,
                "step_qty": offer.step_qty,
                "next_valid_qty": next_valid_quantity(
                    qty if isinstance(qty, int) else 0, offer.min_qty, offer.step_qty
                ),
                "previous_valid_qty": previous_valid_quantity(qty, offer.min_qty, offer.step_qty)
                if isinstance(qty, int)
                else None,
            },
        )
    available = offer.balance.available_qty if hasattr(offer, "balance") else 0
    if qty > available:
        suggestion = previous_valid_quantity(available, offer.min_qty, offer.step_qty)
        raise conflict(
            "INSUFFICIENT_STOCK",
            f"Il reste {max(0, available)} lots disponibles.",
            {"sku": offer.sku, "requested": qty, "available": max(0, available), "suggested_qty": suggestion},
        )
    unit, _ = applicable_unit_price(terms_of(offer), qty)
    if existing:
        existing.qty = qty
        existing.seen_unit_price_millimes = unit
        existing.seen_offer_version = offer.version
        existing.save()
    else:
        CartLine.objects.create(
            cart=cart, offer=offer, qty=qty, seen_unit_price_millimes=unit, seen_offer_version=offer.version
        )
    cart.version += 1
    cart.save(update_fields=["version", "updated_at"])
    return cart


@transaction.atomic
def remove_line(user, org, offer_id):
    cart = get_cart(user, org, lock=True)
    deleted, _ = CartLine.objects.filter(cart=cart, offer_id=offer_id).delete()
    if deleted:
        cart.version += 1
        cart.save(update_fields=["version", "updated_at"])
    return cart


def _normalise_selection(raw_groups):
    if not isinstance(raw_groups, list) or not raw_groups:
        raise invalid("NO_GROUP_SELECTED", "Sélectionnez au moins un fournisseur.")
    selection = {}
    for g in raw_groups:
        if not isinstance(g, dict) or not g.get("seller_id"):
            raise invalid("VALIDATION_ERROR", "Sélection invalide.")
        method = g.get("method")
        if method not in (DELIVERY, PICKUP):
            raise invalid("VALIDATION_ERROR", "Mode de livraison invalide.")
        if method == DELIVERY and not g.get("address_id"):
            raise invalid("ADDRESS_REQUIRED", "Choisissez une adresse de livraison.")
        selection[str(g["seller_id"])] = {
            "method": method,
            "address_id": str(g.get("address_id")) if method == DELIVERY else None,
        }
        code = promos.normalise_code(g.get("promo_code"))
        if code:
            selection[str(g["seller_id"])]["promo_code"] = code
    return selection


def _snapshot(groups, selection):
    chosen = [g for g in groups if g["seller"]["id"] in selection]
    missing = set(selection) - {g["seller"]["id"] for g in chosen}
    if missing:
        raise conflict(
            "GROUP_NOT_IN_CART",
            "Un fournisseur sélectionné n'est plus dans le panier.",
            {"sellers": sorted(missing)},
        )
    blocking = [
        {
            "seller_id": g["seller"]["id"],
            "seller_name": g["seller"]["name"],
            "errors": g["errors"],
            "missing_millimes": g["missing_millimes"],
            "promo": g["promo"],
            "lines": [
                {
                    "offer_id": line["offer_id"],
                    "sku": line["sku"],
                    "problems": line["problems"],
                    "qty": line["qty"],
                    "available": line["available_qty"],
                    "suggested_qty": line["max_orderable_qty"],
                }
                for line in g["lines"]
                if line["problems"]
            ],
        }
        for g in chosen
        if g["errors"]
    ]
    if blocking:
        insufficient = any("INSUFFICIENT_STOCK" in line["problems"] for b in blocking for line in b["lines"])
        details = {"groups": blocking}
        if insufficient:
            first = next(
                line for b in blocking for line in b["lines"] if "INSUFFICIENT_STOCK" in line["problems"]
            )
            details.update({"sku": first["sku"], "requested": first["qty"], "available": first["available"]})
            message = f"Il reste {first['available']} lots disponibles pour {first['sku']}."
            raise conflict("INSUFFICIENT_STOCK", message, details)
        raise conflict("CHECKOUT_BLOCKED", "Certains groupes ne peuvent pas être validés.", details)
    snapshot = {
        "groups": [
            {
                "seller_id": g["seller"]["id"],
                "seller_name": g["seller"]["name"],
                "method": g["method"],
                "address": g["address"],
                "pickup_address": g["pickup_address"],
                "lead_time_days": g["lead_time_days"],
                "subtotal_millimes": g["subtotal_millimes"],
                "promo_code": (g["promo"] or {}).get("code", ""),
                "discount_millimes": g["discount_millimes"],
                "fee_millimes": g["fee_millimes"],
                "total_millimes": g["total_millimes"],
                "lines": [
                    {
                        k: line[k]
                        for k in (
                            "offer_id",
                            "offer_version",
                            "sku",
                            "qty",
                            "unit_price_millimes",
                            "tier_min_qty",
                            "line_total_millimes",
                            "pieces_per_unit",
                            "sale_unit",
                        )
                    }
                    | {
                        "name_fr": line["product"]["name_fr"],
                        "name_ar": line["product"]["name_ar"],
                        "variant": line["product"]["variant"],
                    }
                    for line in g["lines"]
                ],
            }
            for g in chosen
        ]
    }
    snapshot["total_millimes"] = sum(g["total_millimes"] for g in snapshot["groups"])
    return snapshot


def fingerprint(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()


def _require_buyer_can_order(org):
    if org.status != Organization.Status.APPROVED:
        raise BusinessError(
            "ORG_NOT_APPROVED",
            "Votre entreprise ne peut pas passer de commande actuellement.",
            http_status=403,
        )


@transaction.atomic
def create_quote(user, org, raw_groups):
    _require_buyer_can_order(org)
    selection = _normalise_selection(raw_groups)
    cart = get_cart(user, org, lock=True)
    groups = compute_groups(cart, org, selection)
    snapshot = _snapshot(groups, selection)
    CheckoutQuote.objects.filter(cart=cart, status=CheckoutQuote.Status.OPEN).update(
        status=CheckoutQuote.Status.SUPERSEDED
    )
    quote = CheckoutQuote.objects.create(
        cart=cart,
        user=user,
        organization=org,
        cart_version=cart.version,
        selection=selection,
        snapshot=snapshot,
        fingerprint=fingerprint(snapshot),
        total_millimes=snapshot["total_millimes"],
        expires_at=timezone.now() + timedelta(minutes=settings.STOCKLINK["QUOTE_TTL_MINUTES"]),
    )
    return quote


def quote_payload(quote):
    return {
        "quote_id": str(quote.id),
        "cart_version": quote.cart_version,
        "expires_at": quote.expires_at,
        "total_millimes": quote.total_millimes,
        "groups": quote.snapshot["groups"],
        "disclaimer": "Le devis ne garantit pas la disponibilité : le stock est vérifié à la confirmation.",
    }


def _next_reference():
    with connection.cursor() as cur:
        cur.execute("SELECT nextval('order_number_seq')")
        n = cur.fetchone()[0]
    return f"SL-{timezone.now():%y}{n:07d}"


def confirm(user, org, quote_id, cart_version):
    """Body of POST /checkout/confirm, executed inside run_idempotent's transaction."""
    from apps.orders.models import Order, OrderEvent, OrderItem

    _require_buyer_can_order(org)
    quote = CheckoutQuote.objects.select_for_update().filter(pk=quote_id, organization=org, user=user).first()
    if not quote:
        raise not_found("Devis introuvable.")
    if quote.status == CheckoutQuote.Status.CONFIRMED:
        group = CheckoutGroup.objects.filter(quote=quote).first()
        refs = (
            list(Order.objects.filter(checkout_group=group).values_list("reference", flat=True))
            if group
            else []
        )
        raise conflict("QUOTE_ALREADY_CONFIRMED", "Ce devis a déjà été validé.", {"orders": refs})
    if quote.status != CheckoutQuote.Status.OPEN:
        raise conflict("QUOTE_SUPERSEDED", "Ce devis a été remplacé. Vérifiez le nouveau récapitulatif.")
    if quote.expires_at <= timezone.now():
        raise conflict("QUOTE_EXPIRED", "Le devis a expiré. Un nouveau récapitulatif est nécessaire.")
    cart = Cart.objects.select_for_update().get(pk=quote.cart_id)
    if cart.version != cart_version or quote.cart_version != cart_version:
        raise conflict(
            "CART_CHANGED", "Le panier a changé depuis le devis. Vérifiez le nouveau récapitulatif."
        )
    offer_ids = [line["offer_id"] for g in quote.snapshot["groups"] for line in g["lines"]]
    # Lock order: quote → cart → promo codes (by id) → balances (by offer id). Usage limits become race-free.
    locked_promos = {(str(p.seller_id), p.code): p for p in promos.lock_promos(quote.selection)}
    balances = lock_balances(offer_ids)
    # Re-verify everything with the locked balances.
    groups = compute_groups(cart, org, quote.selection)
    snapshot = _snapshot(groups, quote.selection)
    if fingerprint(snapshot) != quote.fingerprint:
        raise conflict(
            "QUOTE_CHANGED",
            "Les conditions ont changé (prix, frais ou disponibilité). Une nouvelle confirmation est nécessaire.",
            {
                "previous_total_millimes": quote.total_millimes,
                "new_total_millimes": snapshot["total_millimes"],
                "difference_millimes": snapshot["total_millimes"] - quote.total_millimes,
            },
        )
    now = timezone.now()
    group = CheckoutGroup.objects.create(
        buyer=org, placed_by=user, quote=quote, total_millimes=snapshot["total_millimes"]
    )
    deadline = now + timedelta(hours=settings.STOCKLINK["ORDER_ACCEPT_HOURS"])
    sellers = {
        str(s.id): s for s in Organization.objects.filter(id__in=[g["seller_id"] for g in snapshot["groups"]])
    }
    offers = {str(o.id): o for o in SellerOffer.objects.select_related("product").filter(id__in=offer_ids)}
    orders = []
    for g in snapshot["groups"]:
        addr = g["address"] or {}
        order = Order.objects.create(
            reference=_next_reference(),
            checkout_group=group,
            buyer=org,
            seller=sellers[g["seller_id"]],
            placed_by=user,
            method=g["method"],
            buyer_name=str(org),
            seller_name=g["seller_name"],
            recipient_name=addr.get("recipient_name", user.full_name),
            recipient_phone=addr.get("phone", org.phone),
            ship_governorate=addr.get("governorate", ""),
            ship_city=addr.get("city", ""),
            ship_line=addr.get("line", ""),
            pickup_address=g["pickup_address"],
            lead_time_days=g["lead_time_days"] or 0,
            subtotal_millimes=g["subtotal_millimes"],
            promo_code=g["promo_code"],
            discount_millimes=g["discount_millimes"],
            fee_millimes=g["fee_millimes"],
            total_millimes=g["total_millimes"],
            accept_deadline=deadline,
            submitted_at=now,
        )
        for line in g["lines"]:
            offer = offers[line["offer_id"]]
            OrderItem.objects.create(
                order=order,
                offer=offer,
                product=offer.product,
                sku=line["sku"],
                product_name_fr=line["name_fr"],
                product_name_ar=line["name_ar"],
                variant=line["variant"],
                sale_unit=line["sale_unit"],
                pieces_per_unit=line["pieces_per_unit"],
                qty=line["qty"],
                unit_price_millimes=line["unit_price_millimes"],
                tier_min_qty=line["tier_min_qty"],
                line_total_millimes=line["line_total_millimes"],
            )
            apply_movement(
                balances[line["offer_id"]],
                physical_delta=0,
                reserved_delta=line["qty"],
                reason=StockMovement.Reason.ORDER_RESERVED,
                event_key=f"order:{order.id}:reserve:{line['offer_id']}",
                actor=user,
                reference_type="order",
                reference_id=order.id,
            )
        if g["discount_millimes"] > 0:
            PromoRedemption.objects.create(
                promo=locked_promos[(g["seller_id"], g["promo_code"])],
                order=order,
                buyer=org,
                discount_millimes=g["discount_millimes"],
            )
        OrderEvent.objects.create(
            order=order, from_status="", to_status=Order.Status.SUBMITTED, actor=user, actor_organization=org
        )
        enqueue("ORDER_SUBMITTED", f"order_submitted:{order.id}", order_id=str(order.id))
        orders.append(order)
    # Remove only the validated lines; other groups stay intact.
    CartLine.objects.filter(cart=cart, offer_id__in=offer_ids).delete()
    cart.version += 1
    cart.save(update_fields=["version", "updated_at"])
    quote.status = CheckoutQuote.Status.CONFIRMED
    quote.save(update_fields=["status"])
    body = {
        "checkout_group_id": str(group.id),
        "total_millimes": group.total_millimes,
        "orders": [
            {
                "id": str(o.id),
                "reference": o.reference,
                "seller_name": o.seller_name,
                "discount_millimes": o.discount_millimes,
                "total_millimes": o.total_millimes,
                "method": o.method,
            }
            for o in orders
        ],
    }
    return 201, body


def promo_preview(user, org, seller_id, code):
    """Checks a code against the current cart for one wholesaler (nothing reserved, nothing counted)."""
    subtotal = cart_seller_subtotals(user, org).get(str(seller_id))
    if subtotal is None:
        raise conflict("GROUP_NOT_IN_CART", "Ce fournisseur n'est pas dans votre panier.")
    result = promos.evaluate(code, seller_id=seller_id, buyer=org, subtotal=subtotal)
    return {"seller_id": str(seller_id), "subtotal_millimes": subtotal, **result.payload()}
