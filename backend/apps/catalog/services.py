from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.audit.models import audit
from apps.catalog.models import Brand, Category, PriceTier, Product, SellerOffer
from apps.common.errors import conflict, invalid, not_found
from apps.common.geo import normalize_city
from apps.inventory.models import InventoryBalance, StockMovement
from apps.inventory.services import apply_movement, lock_balances
from apps.organizations.models import DeliveryRule
from apps.pricing.engine import Tier, validate_tiers
from apps.subscriptions import services as subs


def visible_offers():
    """Offers a buyer may discover: published, not archived, approved product, active approved seller."""
    return SellerOffer.objects.filter(
        is_published=True,
        archived_at__isnull=True,
        product__status=Product.Status.APPROVED,
        seller__status="APPROVED",
        seller_id__in=subs.active_seller_ids_subquery(),
    )


def delivers_to_filter(governorate, city):
    city_n = normalize_city(city or "")
    return Exists(
        DeliveryRule.objects.filter(
            seller_id=OuterRef("seller_id"), governorate=governorate, is_active=True
        ).filter(Q(city="") | Q(city=city_n))
    )


def get_or_create_brand(name):
    name = (name or "").strip()
    if not name:
        return None
    brand = Brand.objects.filter(name__iexact=name).first()
    return brand or Brand.objects.create(name=name)


def _clean_tiers(raw_tiers, base_price, min_qty):
    tiers = []
    for t in raw_tiers or []:
        try:
            tiers.append(Tier(int(t["min_qty"]), int(t["unit_price_millimes"])))
        except (KeyError, TypeError, ValueError):
            raise invalid("INVALID_TIERS", "Paliers invalides.")
    errors = validate_tiers(base_price, tiers, min_qty)
    if errors:
        raise invalid(
            "INVALID_TIERS",
            "Paliers invalides : seuils croissants et prix décroissants requis.",
            {"errors": errors},
        )
    return tiers


def _validate_qty_rules(min_qty, step_qty, pieces):
    errors = {}
    if min_qty < 1:
        errors["min_qty"] = ["MIN_1"]
    if step_qty < 1:
        errors["step_qty"] = ["MIN_1"]
    if pieces < 1:
        errors["pieces_per_unit"] = ["MIN_1"]
    if errors:
        raise invalid("VALIDATION_ERROR", "Valeurs invalides.", {"fields": errors})


@transaction.atomic
def create_offer(*, seller, actor, data):
    product = Product.objects.filter(pk=data["product_id"]).exclude(status=Product.Status.REJECTED).first()
    if not product or product.status == Product.Status.MERGED:
        raise invalid("INVALID_PRODUCT", "Référence produit invalide.")
    if product.status == Product.Status.PENDING and product.submitted_by_id != seller.id:
        raise invalid("INVALID_PRODUCT", "Référence produit en attente de validation.")
    _validate_qty_rules(data["min_qty"], data["step_qty"], data["pieces_per_unit"])
    tiers = _clean_tiers(data.get("tiers"), data["base_price_millimes"], data["min_qty"])
    org = subs.lock_org(seller.id)
    if data.get("is_published"):
        subs.require_offer_quota(org, 1)
    if SellerOffer.objects.filter(seller=seller, sku=data["sku"]).exists():
        raise conflict(
            "SKU_TAKEN", "Ce SKU existe déjà dans votre catalogue.", {"fields": {"sku": ["SKU_TAKEN"]}}
        )
    offer = SellerOffer.objects.create(
        seller=seller,
        product=product,
        sku=data["sku"],
        sale_unit=data["sale_unit"],
        pieces_per_unit=data["pieces_per_unit"],
        min_qty=data["min_qty"],
        step_qty=data["step_qty"],
        base_price_millimes=data["base_price_millimes"],
        low_stock_threshold=data.get("low_stock_threshold", 0),
        lead_time_days=data.get("lead_time_days", 1),
        is_published=bool(data.get("is_published")),
    )
    PriceTier.objects.bulk_create(
        [PriceTier(offer=offer, min_qty=t.min_qty, unit_price_millimes=t.unit_price_millimes) for t in tiers]
    )
    balance = InventoryBalance.objects.create(offer=offer)
    initial = int(data.get("physical_qty") or 0)
    if initial < 0:
        raise invalid("VALIDATION_ERROR", "Stock négatif.", {"fields": {"physical_qty": ["NEGATIVE"]}})
    if initial:
        balance = lock_balances([offer.id])[str(offer.id)]
        apply_movement(
            balance,
            physical_delta=initial,
            reserved_delta=0,
            reason=StockMovement.Reason.INITIAL,
            event_key=f"initial:{offer.id}",
            actor=actor,
            reference_type="offer",
            reference_id=offer.id,
            comment="Stock initial",
        )
    audit(actor, "OFFER_CREATED", offer, organization=seller, sku=offer.sku)
    return offer


def has_history(offer):
    from apps.orders.models import OrderItem

    return (
        StockMovement.objects.filter(offer=offer).exists() or OrderItem.objects.filter(offer=offer).exists()
    )


PRICE_FIELDS = {"base_price_millimes", "tiers"}


@transaction.atomic
def update_offer(*, offer_id, seller, actor, ctx, data):
    org = subs.lock_org(seller.id)
    offer = SellerOffer.objects.select_for_update().filter(pk=offer_id, seller=seller).first()
    if not offer:
        raise not_found()
    if offer.version != data.pop("version"):
        raise conflict(
            "VERSION_CONFLICT",
            "L'offre a été modifiée entre-temps. Actualisez.",
            {"current_version": offer.version},
        )
    if offer.archived_at:
        raise conflict("OFFER_ARCHIVED", "Offre archivée.")
    if PRICE_FIELDS & set(data):
        ctx.require("prices.edit")
    if "pieces_per_unit" in data and data["pieces_per_unit"] != offer.pieces_per_unit and has_history(offer):
        raise conflict(
            "PACK_CHANGE_REQUIRES_NEW_OFFER",
            "Le conditionnement d'une offre déjà mouvementée ne peut pas changer : créez une nouvelle offre.",
        )
    if data.get("is_published") and not offer.is_published:
        subs.require_offer_quota(org, 1)
    changes = {}
    for field in (
        "sale_unit",
        "pieces_per_unit",
        "min_qty",
        "step_qty",
        "base_price_millimes",
        "low_stock_threshold",
        "lead_time_days",
        "is_published",
    ):
        if field in data and getattr(offer, field) != data[field]:
            changes[field] = [getattr(offer, field), data[field]]
            setattr(offer, field, data[field])
    _validate_qty_rules(offer.min_qty, offer.step_qty, offer.pieces_per_unit)
    if "tiers" in data:
        tiers = _clean_tiers(data["tiers"], offer.base_price_millimes, offer.min_qty)
        old = [(t.min_qty, t.unit_price_millimes) for t in offer.tiers.all()]
        new = [(t.min_qty, t.unit_price_millimes) for t in tiers]
        if old != new:
            changes["tiers"] = [old, new]
            offer.tiers.all().delete()
            PriceTier.objects.bulk_create(
                [PriceTier(offer=offer, min_qty=a, unit_price_millimes=b) for a, b in new]
            )
    else:
        _clean_tiers(
            [{"min_qty": t.min_qty, "unit_price_millimes": t.unit_price_millimes} for t in offer.tiers.all()],
            offer.base_price_millimes,
            offer.min_qty,
        )
    if changes:
        offer.version += 1
        offer.save()
        audit(actor, "OFFER_UPDATED", offer, organization=seller, changes=changes)
    return offer


@transaction.atomic
def archive_offer(*, offer_id, seller, actor):
    offer = SellerOffer.objects.select_for_update().filter(pk=offer_id, seller=seller).first()
    if not offer:
        raise not_found()
    if offer.archived_at:
        return offer
    offer.archived_at = timezone.now()
    offer.is_published = False
    offer.version += 1
    offer.save()
    audit(actor, "OFFER_ARCHIVED", offer, organization=seller)
    return offer


@transaction.atomic
def submit_product(*, seller, actor, data):
    category = Category.objects.filter(code=data["category"], is_active=True).first()
    if not category:
        raise invalid("VALIDATION_ERROR", "Catégorie inconnue.", {"fields": {"category": ["UNKNOWN"]}})
    product = Product.objects.create(
        category=category,
        brand=get_or_create_brand(data.get("brand")),
        name_fr=data["name_fr"].strip(),
        name_ar=(data.get("name_ar") or "").strip(),
        variant=(data.get("variant") or "").strip(),
        net_content=data.get("net_content"),
        net_unit=data.get("net_unit") or "",
        gtin=(data.get("gtin") or "").strip(),
        status=Product.Status.PENDING,
        submitted_by=seller,
    )
    audit(actor, "PRODUCT_SUBMITTED", product, organization=seller)
    return product


@transaction.atomic
def review_product(*, product_id, admin, decision, note="", merge_into=None):
    product = Product.objects.select_for_update().filter(pk=product_id).first()
    if not product:
        raise not_found()
    if product.status != Product.Status.PENDING:
        raise conflict("INVALID_STATE", "Référence déjà traitée.")
    if decision == "APPROVE":
        if (
            product.gtin
            and Product.objects.filter(gtin=product.gtin, status=Product.Status.APPROVED).exists()
        ):
            raise conflict(
                "GTIN_DUPLICATE", "Un produit validé porte déjà ce GTIN : rapprochez plutôt les doublons."
            )
        product.status = Product.Status.APPROVED
    elif decision == "REJECT":
        if not note.strip():
            raise invalid("REASON_REQUIRED", "Motif obligatoire.")
        product.status = Product.Status.REJECTED
    elif decision == "MERGE":
        target = Product.objects.filter(pk=merge_into, status=Product.Status.APPROVED).first()
        if not target or target.pk == product.pk:
            raise invalid("INVALID_TARGET", "Produit cible invalide.")
        # Explicit admin decision only — never automatic. Offers are re-pointed; history kept via merged_into.
        moved = list(SellerOffer.objects.filter(product=product).values_list("id", flat=True))
        SellerOffer.objects.filter(product=product).update(product=target)
        product.status = Product.Status.MERGED
        product.merged_into = target
        audit(admin, "PRODUCT_MERGED", product, target=str(target.pk), offers=[str(i) for i in moved])
    else:
        raise invalid("INVALID_DECISION", "Décision invalide.")
    product.review_note = note
    product.save()
    if decision != "MERGE":
        audit(admin, f"PRODUCT_{decision}", product, internal_note=note)
    return product
