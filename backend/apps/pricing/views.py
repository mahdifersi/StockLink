from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.common.errors import not_found
from apps.common.pagination import StandardPagination
from apps.common.views import OrgAPIView
from apps.pricing import promos
from apps.pricing.models import PromoCode


class PromoFieldsSerializer(serializers.Serializer):
    description = serializers.CharField(required=False, allow_blank=True, max_length=200)
    percent_bp = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=9000)
    amount_millimes = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    min_subtotal_millimes = serializers.IntegerField(required=False, min_value=0)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    max_uses = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    max_uses_per_buyer = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    is_active = serializers.BooleanField(required=False)


class PromoCreateSerializer(PromoFieldsSerializer):
    code = serializers.CharField(max_length=40)
    kind = serializers.ChoiceField(choices=PromoCode.Kind.choices)


class PromoUpdateSerializer(PromoFieldsSerializer):
    expected_version = serializers.IntegerField(required=False)


def promo_ctx(view):
    """Promo codes are prices: wholesaler owner only (prices.edit)."""
    ctx = view.ctx
    ctx.require_seller("prices.edit")
    ctx.require_can_operate()
    return ctx


class SellerPromoCodesView(OrgAPIView):
    @extend_schema(
        operation_id="seller_promo_codes_list",
        parameters=[OpenApiParameter("status", str, description="active | inactive | all")],
        responses={200: OpenApiResponse(description="Codes promo du grossiste")},
    )
    def get(self, request):
        ctx = promo_ctx(self)
        qs = PromoCode.objects.filter(seller=ctx.organization).order_by("-created_at", "id")
        status = request.query_params.get("status", "all")
        if status == "active":
            qs = qs.filter(is_active=True)
        elif status == "inactive":
            qs = qs.filter(is_active=False)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([promos.promo_payload(p) for p in page])

    @extend_schema(request=PromoCreateSerializer, responses={201: OpenApiResponse(description="Code créé")})
    def post(self, request):
        ctx = promo_ctx(self)
        s = PromoCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        promo = promos.create_promo(seller=ctx.organization, actor=request.user, data=dict(s.validated_data))
        return Response(promos.promo_payload(promo), status=201)


class SellerPromoCodeDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Code promo")})
    def get(self, request, promo_id):
        ctx = promo_ctx(self)
        promo = PromoCode.objects.filter(pk=promo_id, seller=ctx.organization).first()
        if not promo:
            raise not_found()
        return Response(promos.promo_payload(promo))

    @extend_schema(request=PromoUpdateSerializer, responses={200: OpenApiResponse(description="Code modifié")})
    def patch(self, request, promo_id):
        ctx = promo_ctx(self)
        s = PromoUpdateSerializer(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        expected = data.pop("expected_version", None)
        promo = promos.update_promo(
            seller=ctx.organization, actor=request.user, promo_id=promo_id, data=data, expected_version=expected
        )
        return Response(promos.promo_payload(promo))
