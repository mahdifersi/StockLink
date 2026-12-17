"""Wholesaler promo codes: validation for a cart group and management by the wholesaler owner.

A code belongs to one wholesaler and only discounts that wholesaler's goods. It is evaluated by the
server when the quote is built, re-evaluated under lock at confirmation (usage limits are race-free),
then frozen on the order. Uses of rejected, cancelled or expired orders are released.
"""

import re
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.audit.models import audit
from apps.common.errors import conflict, invalid, not_found
from apps.pricing.engine import promo_discount
from apps.pricing.models import PromoCode, PromoRedemption

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,31}$")
RELEASED_STATUSES = ("REJECTED", "CANCELLED", "EXPIRED")
EDITABLE = {
    "description",
    "min_subtotal_millimes",
    "starts_at",
    "ends_at",
    "max_uses",
    "max_uses_per_buyer",
    "is_active",
    "percent_bp",
    "amount_millimes",
}


def normalise_code(raw) -> str:
    return (raw or "").strip().upper() if isinstance(raw, str) else ""


@dataclass
class PromoResult:
    code: str
    promo: PromoCode | None = None
    discount_millimes: int = 0
    error: str | None = None
    details: dict | None = None

    def payload(self):
        return {
            "code": self.code,
            "discount_millimes": self.discount_millimes,
            "error": self.error,
            "details": self.details or {},
            "description": self.promo.description if self.promo and not self.error else "",
        }


def active_uses(promo, buyer=None):
    qs = PromoRedemption.objects.filter(promo=promo).exclude(order__status__in=RELEASED_STATUSES)
    if buyer is not None:
        qs = qs.filter(buyer=buyer)
    return qs.count()


def evaluate(code, *, seller_id, buyer, subtotal, now=None) -> PromoResult:
    """Never reveals whether an inactive code exists: unknown and disabled codes give the same error."""
    code = normalise_code(code)
    result = PromoResult(code=code)
    promo = (
        PromoCode.objects.filter(seller_id=seller_id, code=code, is_active=True).first()
        if CODE_RE.match(code)
        else None
    )
    if not promo:
        result.error = "PROMO_UNKNOWN"
        return result
    result.promo = promo
    now = now or timezone.now()
    if promo.starts_at and now < promo.starts_at:
        result.error, result.details = "PROMO_NOT_STARTED", {"starts_at": promo.starts_at.isoformat()}
    elif promo.ends_at and now >= promo.ends_at:
        result.error = "PROMO_EXPIRED"
    elif subtotal < promo.min_subtotal_millimes:
        result.error = "PROMO_MIN_SUBTOTAL"
        result.details = {
            "min_subtotal_millimes": promo.min_subtotal_millimes,
            "missing_millimes": promo.min_subtotal_millimes - subtotal,
        }
    elif promo.max_uses is not None and active_uses(promo) >= promo.max_uses:
        result.error = "PROMO_EXHAUSTED"
    elif promo.max_uses_per_buyer is not None and active_uses(promo, buyer) >= promo.max_uses_per_buyer:
        result.error = "PROMO_ALREADY_USED"
    else:
        result.discount_millimes = promo_discount(
            promo.kind, subtotal, percent_bp=promo.percent_bp, amount_millimes=promo.amount_millimes
        )
    return result


def lock_promos(selection):
    """Locks the promo codes chosen in a checkout selection (deterministic order: by id)."""
    pairs = [
        (sid, normalise_code(sel.get("promo_code")))
        for sid, sel in selection.items()
        if sel.get("promo_code")
    ]
    if not pairs:
        return []
    from django.db.models import Q

    cond = Q()
    for sid, code in pairs:
        cond |= Q(seller_id=sid, code=code)
    return list(PromoCode.objects.select_for_update().filter(cond).order_by("id"))


# --- Management by the wholesaler -------------------------------------------------------------


def _validate(data, kind):
    errors = {}
    if kind == PromoCode.Kind.PERCENT:
        bp = data.get("percent_bp")
        if bp is None or not (1 <= bp <= 9000):
            errors["percent_bp"] = ["PROMO_PERCENT_RANGE"]
        data["amount_millimes"] = None
    elif kind == PromoCode.Kind.AMOUNT:
        amount = data.get("amount_millimes")
        if amount is None or amount <= 0:
            errors["amount_millimes"] = ["PROMO_AMOUNT_POSITIVE"]
        data["percent_bp"] = None
    if (data.get("min_subtotal_millimes") or 0) < 0:
        errors["min_subtotal_millimes"] = ["INVALID"]
    if data.get("starts_at") and data.get("ends_at") and data["ends_at"] <= data["starts_at"]:
        errors["ends_at"] = ["PROMO_PERIOD"]
    for key in ("max_uses", "max_uses_per_buyer"):
        if data.get(key) is not None and data[key] < 1:
            errors[key] = ["INVALID"]
    if errors:
        raise invalid("VALIDATION_ERROR", "Certaines valeurs sont invalides.", {"fields": errors})


@transaction.atomic
def create_promo(*, seller, actor, data):
    code = normalise_code(data.get("code"))
    if not CODE_RE.match(code):
        raise invalid(
            "PROMO_CODE_FORMAT",
            "Code de 3 à 32 caractères : lettres, chiffres, tiret ou souligné.",
            {"fields": {"code": ["PROMO_CODE_FORMAT"]}},
        )
    kind = data.get("kind")
    if kind not in PromoCode.Kind.values:
        raise invalid("VALIDATION_ERROR", "Type de remise invalide.", {"fields": {"kind": ["INVALID"]}})
    data = {k: v for k, v in data.items() if k in EDITABLE}
    _validate(data, kind)
    if PromoCode.objects.filter(seller=seller, code=code).exists():
        raise conflict("PROMO_CODE_TAKEN", "Ce code existe déjà.", {"fields": {"code": ["PROMO_CODE_TAKEN"]}})
    promo = PromoCode.objects.create(seller=seller, code=code, kind=kind, created_by=actor, **data)
    audit(actor, "PROMO_CREATED", promo, organization=seller, code=code, kind=kind)
    return promo


@transaction.atomic
def update_promo(*, seller, actor, promo_id, data, expected_version):
    promo = PromoCode.objects.select_for_update().filter(pk=promo_id, seller=seller).first()
    if not promo:
        raise not_found()
    if expected_version is not None and expected_version != promo.version:
        raise conflict(
            "VERSION_CONFLICT",
            "Le code a été modifié entre-temps. Actualisez.",
            {"current_version": promo.version},
        )
    changes = {k: v for k, v in data.items() if k in EDITABLE}
    merged = {f: getattr(promo, f) for f in EDITABLE} | changes
    _validate(merged, promo.kind)
    for k, v in changes.items():
        setattr(promo, k, v)
    promo.version += 1
    promo.save()
    audit(actor, "PROMO_UPDATED", promo, organization=seller, changes=sorted(changes))
    return promo


def promo_payload(promo, with_stats=True):
    body = {
        "id": str(promo.id),
        "code": promo.code,
        "description": promo.description,
        "kind": promo.kind,
        "percent_bp": promo.percent_bp,
        "amount_millimes": promo.amount_millimes,
        "min_subtotal_millimes": promo.min_subtotal_millimes,
        "starts_at": promo.starts_at,
        "ends_at": promo.ends_at,
        "max_uses": promo.max_uses,
        "max_uses_per_buyer": promo.max_uses_per_buyer,
        "is_active": promo.is_active,
        "version": promo.version,
        "created_at": promo.created_at,
    }
    if with_stats:
        uses = PromoRedemption.objects.filter(promo=promo).exclude(order__status__in=RELEASED_STATUSES)
        body["uses"] = uses.count()
        body["discount_total_millimes"] = sum(uses.values_list("discount_millimes", flat=True))
    return body
