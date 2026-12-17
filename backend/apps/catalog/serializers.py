from rest_framework import serializers

from apps.catalog.models import Category, Product, SellerOffer
from apps.pricing.engine import OfferTerms, Tier, applicable_unit_price, next_tier, per_piece_display


class CategorySerializer(serializers.ModelSerializer):
    parent = serializers.SlugRelatedField(slug_field="code", read_only=True)

    class Meta:
        model = Category
        fields = ["id", "code", "name_fr", "name_ar", "parent", "position", "is_active"]


class TierInput(serializers.Serializer):
    min_qty = serializers.IntegerField(min_value=2)
    unit_price_millimes = serializers.IntegerField(min_value=1)


class OfferCreateSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    sku = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9\-_.]{0,63}$")
    sale_unit = serializers.ChoiceField(choices=SellerOffer.SaleUnit.choices)
    pieces_per_unit = serializers.IntegerField(min_value=1, max_value=10000)
    min_qty = serializers.IntegerField(min_value=1, max_value=100000)
    step_qty = serializers.IntegerField(min_value=1, max_value=100000)
    base_price_millimes = serializers.IntegerField(min_value=1)
    tiers = TierInput(many=True, required=False)
    low_stock_threshold = serializers.IntegerField(min_value=0, required=False)
    lead_time_days = serializers.IntegerField(min_value=0, max_value=60, required=False)
    physical_qty = serializers.IntegerField(min_value=0, required=False)
    is_published = serializers.BooleanField(required=False)


class OfferUpdateSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    sale_unit = serializers.ChoiceField(choices=SellerOffer.SaleUnit.choices, required=False)
    pieces_per_unit = serializers.IntegerField(min_value=1, max_value=10000, required=False)
    min_qty = serializers.IntegerField(min_value=1, required=False)
    step_qty = serializers.IntegerField(min_value=1, required=False)
    base_price_millimes = serializers.IntegerField(min_value=1, required=False)
    tiers = TierInput(many=True, required=False)
    low_stock_threshold = serializers.IntegerField(min_value=0, required=False)
    lead_time_days = serializers.IntegerField(min_value=0, max_value=60, required=False)
    is_published = serializers.BooleanField(required=False)


class ProductSubmitSerializer(serializers.Serializer):
    category = serializers.CharField(max_length=60)
    brand = serializers.CharField(max_length=80, required=False, allow_blank=True)
    name_fr = serializers.CharField(max_length=160)
    name_ar = serializers.CharField(max_length=160, required=False, allow_blank=True)
    variant = serializers.CharField(max_length=80, required=False, allow_blank=True)
    net_content = serializers.DecimalField(max_digits=10, decimal_places=3, required=False, allow_null=True)
    net_unit = serializers.ChoiceField(choices=Product.NetUnit.choices, required=False, allow_blank=True)
    gtin = serializers.RegexField(r"^\d{8,14}$", required=False, allow_blank=True)


def product_data(p):
    return {
        "id": str(p.id),
        "name_fr": p.name_fr,
        "name_ar": p.name_ar,
        "variant": p.variant,
        "net_content": str(p.net_content) if p.net_content is not None else None,
        "net_unit": p.net_unit,
        "gtin": p.gtin,
        "brand": p.brand.name if p.brand_id else None,
        "category": {"code": p.category.code, "name_fr": p.category.name_fr, "name_ar": p.category.name_ar},
        "photo_url": p.photo.url if p.photo else None,
        "status": p.status,
    }


def terms_of(offer):
    return OfferTerms(
        min_qty=offer.min_qty,
        step_qty=offer.step_qty,
        pieces_per_unit=offer.pieces_per_unit,
        base_price_millimes=offer.base_price_millimes,
        tiers=tuple(Tier(t.min_qty, t.unit_price_millimes) for t in offer.tiers.all()),
    )


def offer_data(offer, *, show_amounts=True, include_stock=True, seller_view=False):
    terms = terms_of(offer)
    balance = getattr(offer, "balance", None)
    available = balance.available_qty if balance else 0
    unit, _ = applicable_unit_price(terms, offer.min_qty)
    nt = next_tier(terms, offer.min_qty)
    data = {
        "id": str(offer.id),
        "sku": offer.sku,
        "version": offer.version,
        "product": product_data(offer.product),
        "seller": {"id": str(offer.seller_id), "name": str(offer.seller)},
        "sale_unit": offer.sale_unit,
        "pieces_per_unit": offer.pieces_per_unit,
        "min_qty": offer.min_qty,
        "step_qty": offer.step_qty,
        "lead_time_days": offer.lead_time_days,
        "is_published": offer.is_published,
        "archived": offer.archived_at is not None,
    }
    if show_amounts:
        data.update(
            {
                "base_price_millimes": offer.base_price_millimes,
                "per_piece_millimes": per_piece_display(unit, offer.pieces_per_unit),
                "tiers": [
                    {"min_qty": t.min_qty, "unit_price_millimes": t.unit_price_millimes} for t in terms.tiers
                ],
                "next_tier": {"min_qty": nt.min_qty, "unit_price_millimes": nt.unit_price_millimes}
                if nt
                else None,
            }
        )
    if include_stock:
        data["available_qty"] = max(0, available)
        data["in_stock"] = available >= offer.min_qty
    if seller_view and balance:
        data["physical_qty"] = balance.physical_qty
        data["reserved_qty"] = balance.reserved_qty
        data["stock_version"] = balance.version
        data["low_stock_threshold"] = offer.low_stock_threshold
        data["low_stock"] = bool(offer.low_stock_threshold) and available <= offer.low_stock_threshold
    return data
