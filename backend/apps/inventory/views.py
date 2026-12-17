from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.catalog.models import SellerOffer
from apps.common.errors import invalid, not_found
from apps.common.views import OrgAPIView
from apps.inventory import services
from apps.inventory.models import InventoryBalance, StockMovement


class AdjustmentSerializer(serializers.Serializer):
    physical_delta = serializers.IntegerField()
    reason = serializers.ChoiceField(choices=[r.value for r in services.MANUAL_REASONS])
    comment = serializers.CharField(max_length=240)
    expected_version = serializers.IntegerField()
    client_key = serializers.CharField(max_length=64)


def balance_data(b):
    return {
        "offer_id": str(b.offer_id),
        "sku": b.offer.sku,
        "product_name_fr": b.offer.product.name_fr,
        "product_name_ar": b.offer.product.name_ar,
        "variant": b.offer.product.variant,
        "sale_unit": b.offer.sale_unit,
        "pieces_per_unit": b.offer.pieces_per_unit,
        "physical_qty": b.physical_qty,
        "reserved_qty": b.reserved_qty,
        "available_qty": b.available_qty,
        "low_stock_threshold": b.offer.low_stock_threshold,
        "low_stock": bool(b.offer.low_stock_threshold) and b.available_qty <= b.offer.low_stock_threshold,
        "version": b.version,
        "archived": b.offer.archived_at is not None,
        "updated_at": b.updated_at,
    }


def movement_data(m):
    return {
        "id": m.id,
        "physical_delta": m.physical_delta,
        "reserved_delta": m.reserved_delta,
        "physical_after": m.physical_after,
        "reserved_after": m.reserved_after,
        "reason": m.reason,
        "comment": m.comment,
        "reference_type": m.reference_type,
        "reference_id": m.reference_id,
        "actor": m.actor.full_name if m.actor_id else None,
        "created_at": m.created_at,
    }


class InventoryListView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Soldes")})
    def get(self, request):
        ctx = self.ctx
        ctx.require_seller("stock.view")
        ctx.require_can_operate()
        qs = InventoryBalance.objects.select_related("offer__product").filter(offer__seller=ctx.organization)
        p = request.query_params
        if p.get("archived") not in ("1", "true"):
            qs = qs.filter(offer__archived_at__isnull=True)
        if p.get("q"):
            from django.db.models import Q

            qs = qs.filter(Q(offer__sku__icontains=p["q"]) | Q(offer__product__name_fr__icontains=p["q"]))
        if p.get("low_stock") in ("1", "true"):
            from django.db.models import F

            qs = qs.filter(
                offer__low_stock_threshold__gt=0,
                physical_qty__lte=F("reserved_qty") + F("offer__low_stock_threshold"),
            )
        return self.paginate(qs.order_by("offer__product__name_fr", "offer__sku"), balance_data)


class AdjustmentView(OrgAPIView):
    @extend_schema(
        request=AdjustmentSerializer,
        responses={201: OpenApiResponse(description="Mouvement et nouveau solde")},
    )
    def post(self, request, offer_id):
        ctx = self.ctx
        ctx.require_seller("stock.adjust")
        ctx.require_can_operate()
        offer = SellerOffer.objects.filter(seller=ctx.organization, pk=offer_id).first()
        if not offer:
            raise not_found()
        s = AdjustmentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        balance, movement = services.manual_adjustment(
            offer=offer,
            actor=request.user,
            physical_delta=d["physical_delta"],
            reason=d["reason"],
            comment=d["comment"],
            expected_version=d["expected_version"],
            client_key=d["client_key"],
        )
        balance = InventoryBalance.objects.select_related("offer__product").get(pk=balance.pk)
        return Response({"balance": balance_data(balance), "movement": movement_data(movement)}, status=201)


class MovementsView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Historique")})
    def get(self, request, offer_id):
        ctx = self.ctx
        ctx.require_seller("stock.view")
        offer = SellerOffer.objects.filter(seller=ctx.organization, pk=offer_id).first()
        if not offer:
            raise not_found()
        qs = StockMovement.objects.select_related("actor").filter(offer=offer)
        reason = request.query_params.get("reason")
        if reason:
            if reason not in StockMovement.Reason.values:
                raise invalid("VALIDATION_ERROR", "Motif inconnu.")
            qs = qs.filter(reason=reason)
        for key, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte")):
            if request.query_params.get(key):
                qs = qs.filter(**{lookup: request.query_params[key]})
        return self.paginate(qs.order_by("-created_at", "-id"), movement_data)


class ReconcileView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Écarts registre / solde")})
    def get(self, request):
        ctx = self.ctx
        ctx.require_seller("stock.view")
        return Response({"discrepancies": services.reconcile(ctx.organization)})
