from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.checkout import services
from apps.common import idempotency
from apps.common.errors import not_found
from apps.common.views import OrgAPIView


class CartLineSerializer(serializers.Serializer):
    qty = serializers.IntegerField(min_value=1, max_value=1_000_000)


class QuoteGroupSerializer(serializers.Serializer):
    seller_id = serializers.UUIDField()
    method = serializers.ChoiceField(choices=["DELIVERY", "PICKUP"])
    address_id = serializers.UUIDField(required=False, allow_null=True)
    promo_code = serializers.CharField(required=False, allow_blank=True, max_length=40)


class PromoPreviewSerializer(serializers.Serializer):
    seller_id = serializers.UUIDField()
    code = serializers.CharField(max_length=40)


class QuoteRequestSerializer(serializers.Serializer):
    groups = QuoteGroupSerializer(many=True)


class ConfirmSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField()
    cart_version = serializers.IntegerField()


def buyer(view):
    ctx = view.ctx
    ctx.require_buyer("buy.view")
    ctx.require_approved()
    return ctx


class CartView(OrgAPIView):
    @extend_schema(
        parameters=[OpenApiParameter("address_id", str)],
        responses={200: OpenApiResponse(description="Panier recalculé")},
    )
    def get(self, request):
        ctx = buyer(self)
        return Response(
            services.cart_payload(request.user, ctx.organization, request.query_params.get("address_id"))
        )


class CartLineView(OrgAPIView):
    @extend_schema(
        request=CartLineSerializer, responses={200: OpenApiResponse(description="Panier recalculé")}
    )
    def put(self, request, offer_id):
        ctx = buyer(self)
        ctx.require("buy.order")
        s = CartLineSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.set_line(request.user, ctx.organization, offer_id, s.validated_data["qty"])
        return Response(
            services.cart_payload(request.user, ctx.organization, request.query_params.get("address_id"))
        )

    @extend_schema(responses={200: OpenApiResponse(description="Panier recalculé")})
    def delete(self, request, offer_id):
        ctx = buyer(self)
        services.remove_line(request.user, ctx.organization, offer_id)
        return Response(
            services.cart_payload(request.user, ctx.organization, request.query_params.get("address_id"))
        )


class QuoteView(OrgAPIView):
    @extend_schema(
        request=QuoteRequestSerializer, responses={201: OpenApiResponse(description="Devis 15 min")}
    )
    def post(self, request):
        ctx = buyer(self)
        ctx.require("buy.order")
        s = QuoteRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        groups = [
            {
                **g,
                "seller_id": str(g["seller_id"]),
                "address_id": str(g["address_id"]) if g.get("address_id") else None,
            }
            for g in s.validated_data["groups"]
        ]
        quote = services.create_quote(request.user, ctx.organization, groups)
        return Response(services.quote_payload(quote), status=201)


class ConfirmView(OrgAPIView):
    @extend_schema(
        request=ConfirmSerializer,
        parameters=[
            OpenApiParameter("Idempotency-Key", str, location=OpenApiParameter.HEADER, required=True)
        ],
        responses={
            201: OpenApiResponse(description="Commandes créées"),
            409: OpenApiResponse(description="Conflit"),
        },
    )
    def post(self, request):
        ctx = buyer(self)
        ctx.require("buy.order")
        key = idempotency.get_key(request)
        s = ConfirmSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        payload = {
            "quote_id": str(s.validated_data["quote_id"]),
            "cart_version": s.validated_data["cart_version"],
        }
        status, body = idempotency.run_idempotent(
            organization=ctx.organization,
            user=request.user,
            operation="checkout.confirm",
            key=key,
            payload=payload,
            fn=lambda: services.confirm(
                request.user, ctx.organization, payload["quote_id"], payload["cart_version"]
            ),
        )
        return Response(body, status=200 if body.get("replayed") else status)


class ConfirmationLookupView(OrgAPIView):
    """After a lost response or an expired session: check the outcome before any new attempt (T27)."""

    @extend_schema(
        responses={
            200: OpenApiResponse(description="Résultat enregistré"),
            404: OpenApiResponse(description="Aucun effet"),
        }
    )
    def get(self, request, key):
        ctx = buyer(self)
        rec = idempotency.lookup(ctx.organization, "checkout.confirm", key)
        if not rec or rec.user_id != request.user.id:
            raise not_found("Aucune validation enregistrée pour cette clé.")
        return Response({**rec.response_body, "replayed": True})


class PromoPreviewView(OrgAPIView):
    """Validates a wholesaler promo code against the current cart (the quote re-checks it)."""

    @extend_schema(
        request=PromoPreviewSerializer, responses={200: OpenApiResponse(description="Remise calculée")}
    )
    def post(self, request):
        ctx = buyer(self)
        ctx.require("buy.order")
        s = PromoPreviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(
            services.promo_preview(
                request.user, ctx.organization, s.validated_data["seller_id"], s.validated_data["code"]
            )
        )
