"""Pure pricing computations (no database). Amounts are integer millimes."""

from dataclasses import dataclass, field

from apps.common.money import ceil_div, divide_round_half_up


@dataclass(frozen=True)
class Tier:
    min_qty: int
    unit_price_millimes: int


@dataclass(frozen=True)
class OfferTerms:
    min_qty: int
    step_qty: int
    pieces_per_unit: int
    base_price_millimes: int
    tiers: tuple = ()


def validate_tiers(base_price, tiers, min_qty=1):
    """Thresholds unique & increasing, prices positive & strictly decreasing (base first)."""
    errors = []
    previous_qty = 0
    previous_price = base_price
    for t in sorted(tiers, key=lambda x: x.min_qty):
        if t.min_qty <= previous_qty:
            errors.append("tier_threshold_not_increasing")
        if t.min_qty <= min_qty:
            errors.append("tier_threshold_must_exceed_min_qty")
        if t.unit_price_millimes <= 0:
            errors.append("tier_price_not_positive")
        if t.unit_price_millimes >= previous_price:
            errors.append("tier_price_not_decreasing")
        previous_qty, previous_price = t.min_qty, t.unit_price_millimes
    return sorted(set(errors))


def next_valid_quantity(q, min_qty, step_qty):
    if q <= min_qty:
        return min_qty
    k = ceil_div(q - min_qty, step_qty)
    return min_qty + k * step_qty


def previous_valid_quantity(q, min_qty, step_qty):
    if q < min_qty:
        return None
    return min_qty + ((q - min_qty) // step_qty) * step_qty


def quantity_error(q, min_qty, step_qty):
    """None if valid, else a code. Never corrects silently."""
    if not isinstance(q, int) or isinstance(q, bool):
        return "QTY_NOT_INTEGER"
    if q < min_qty:
        return "QTY_BELOW_MIN"
    if (q - min_qty) % step_qty != 0:
        return "QTY_STEP"
    return None


def applicable_unit_price(terms: OfferTerms, q: int):
    """Best tier reached applies to the whole line. Returns (unit_price, tier_min_qty or None)."""
    price, tier_qty = terms.base_price_millimes, None
    for t in sorted(terms.tiers, key=lambda x: x.min_qty):
        if q >= t.min_qty:
            price, tier_qty = t.unit_price_millimes, t.min_qty
    return price, tier_qty


def next_tier(terms: OfferTerms, q: int):
    for t in sorted(terms.tiers, key=lambda x: x.min_qty):
        if q < t.min_qty:
            return t
    return None


def line_total(terms: OfferTerms, q: int) -> int:
    unit, _ = applicable_unit_price(terms, q)
    return unit * q


def per_piece_display(unit_price_millimes: int, pieces: int) -> int:
    """Display only — never multiply back to get a lot price."""
    return divide_round_half_up(unit_price_millimes, pieces)


@dataclass
class DeliveryTerms:
    method: str  # DELIVERY | PICKUP
    min_order_millimes: int
    fee_millimes: int
    free_threshold_millimes: int | None
    lead_time_days: int


@dataclass
class GroupTotals:
    subtotal_millimes: int
    min_order_millimes: int
    missing_millimes: int
    fee_millimes: int
    total_millimes: int
    meets_minimum: bool
    free_delivery_missing_millimes: int | None = None
    errors: list = field(default_factory=list)
    discount_millimes: int = 0


def promo_discount(
    kind: str, subtotal: int, percent_bp: int | None = None, amount_millimes: int | None = None
) -> int:
    """Discount on goods, in millimes. Percent in basis points rounded half up; a fixed amount is capped
    at the subtotal. Delivery fees are never discounted."""
    if subtotal <= 0:
        return 0
    if kind == "PERCENT":
        return min(subtotal, divide_round_half_up(subtotal * int(percent_bp or 0), 10_000))
    if kind == "AMOUNT":
        return min(subtotal, int(amount_millimes or 0))
    raise ValueError(f"unknown promo kind {kind}")


def group_totals(subtotal: int, delivery: DeliveryTerms, discount: int = 0) -> GroupTotals:
    """Seller minimum and free-delivery threshold apply to goods AFTER the promo discount
    (what the retailer actually pays for goods). Delivery fees are never discounted."""
    discount = max(0, min(discount, subtotal))
    net = subtotal - discount
    missing = max(0, delivery.min_order_millimes - net)
    if delivery.method == "PICKUP":
        fee = 0
        free_missing = None
    else:
        free = delivery.free_threshold_millimes
        if free is not None and net >= free:
            fee = 0
            free_missing = 0
        else:
            fee = delivery.fee_millimes
            free_missing = (free - net) if free is not None else None
    return GroupTotals(
        subtotal_millimes=subtotal,
        min_order_millimes=delivery.min_order_millimes,
        missing_millimes=missing,
        fee_millimes=fee,
        total_millimes=subtotal - discount + fee,
        meets_minimum=missing == 0,
        free_delivery_missing_millimes=free_missing,
        discount_millimes=discount,
    )


@dataclass
class NeedProposal:
    lots: int
    pieces_delivered: int
    surplus_pieces: int
    unit_price_millimes: int
    tier_min_qty: int | None
    goods_millimes: int
    per_piece_millimes: int


def propose_for_need(terms: OfferTerms, need_pieces: int) -> NeedProposal:
    """k = ceil(N/P); if k <= min -> min; else min + step * ceil((k - min)/step)."""
    if need_pieces <= 0:
        raise ValueError("need must be positive")
    k = ceil_div(need_pieces, terms.pieces_per_unit)
    lots = (
        terms.min_qty
        if k <= terms.min_qty
        else terms.min_qty + terms.step_qty * ceil_div(k - terms.min_qty, terms.step_qty)
    )
    unit, tier_qty = applicable_unit_price(terms, lots)
    delivered = lots * terms.pieces_per_unit
    return NeedProposal(
        lots=lots,
        pieces_delivered=delivered,
        surplus_pieces=delivered - need_pieces,
        unit_price_millimes=unit,
        tier_min_qty=tier_qty,
        goods_millimes=unit * lots,
        per_piece_millimes=per_piece_display(unit, terms.pieces_per_unit),
    )
