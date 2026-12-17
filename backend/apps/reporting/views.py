from django.db.models import Count, F
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.catalog.models import Product
from apps.common.csvsafe import csv_response
from apps.common.errors import forbidden
from apps.common.money import format_tnd
from apps.common.views import AdminAPIView, OrgAPIView
from apps.inventory.models import InventoryBalance
from apps.orders.models import Incident, Order, PaymentEvent
from apps.orders.serializers import order_summary
from apps.orders.services import allowed_actions
from apps.organizations.models import Organization
from apps.reporting import services
from apps.subscriptions.models import PlanRequest

PERIOD = [OpenApiParameter("from", str), OpenApiParameter("to", str)]


class SellerDashboardView(OrgAPIView):
    @extend_schema(parameters=PERIOD, responses={200: OpenApiResponse(description="Tableau de bord vendeur")})
    def get(self, request):
        ctx = self.ctx
        ctx.require_seller("orders.view")
        ctx.require_can_operate()
        org = ctx.organization
        amounts = ctx.has("amounts.view")
        orders = Order.objects.filter(seller=org)

        def ser(o):
            return order_summary(o, "SELLER", amounts, allowed_actions(o, ctx))

        to_accept = orders.filter(status="SUBMITTED").order_by("accept_deadline", "id")
        preparing = orders.filter(status__in=["ACCEPTED", "PREPARING"]).order_by("accepted_at", "id")
        low = (
            InventoryBalance.objects.select_related("offer__product")
            .filter(
                offer__seller=org,
                offer__archived_at__isnull=True,
                offer__low_stock_threshold__gt=0,
                physical_qty__lte=F("reserved_qty") + F("offer__low_stock_threshold"),
            )
            .order_by("offer__sku")
        )
        counts = dict(orders.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
        data = {
            "to_accept": [ser(o) for o in to_accept[:10]],
            "to_accept_count": to_accept.count(),
            "preparing": [ser(o) for o in preparing[:10]],
            "preparing_count": preparing.count(),
            "ready_for_pickup_count": counts.get("READY_FOR_PICKUP", 0),
            "shipped_count": counts.get("SHIPPED", 0),
            "low_stock": [
                {
                    "offer_id": str(b.offer_id),
                    "sku": b.offer.sku,
                    "name_fr": b.offer.product.name_fr,
                    "available_qty": b.available_qty,
                    "threshold": b.offer.low_stock_threshold,
                }
                for b in low[:10]
            ],
            "low_stock_count": low.count(),
            "open_incidents": Incident.objects.filter(
                order__seller=org, status__in=["OPEN", "IN_REVIEW"]
            ).count(),
        }
        if amounts:
            start, end = services.parse_period(request.query_params)
            data["metrics"] = services.order_metrics(seller=org, start=start, end=end)
            data["definitions"] = services.DEFINITIONS
            data["recent_payments"] = [
                {
                    "order_id": str(p.order_id),
                    "reference": p.order.reference,
                    "kind": p.kind,
                    "amount_millimes": p.amount_millimes,
                    "occurred_on": p.occurred_on,
                    "method": p.method,
                }
                for p in PaymentEvent.objects.select_related("order")
                .filter(order__seller=org)
                .order_by("-created_at")[:8]
            ]
            data["awaiting_payment_count"] = orders.filter(
                status__in=["DELIVERED", "COLLECTED", "COMPLETED"], payment_status="UNPAID"
            ).count()
        return Response(data)


class BuyerDashboardView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Accueil détaillant")})
    def get(self, request):
        from apps.checkout.services import cart_payload

        ctx = self.ctx
        ctx.require_buyer("buy.view")
        ctx.require_approved()
        org = ctx.organization
        recent = Order.objects.filter(buyer=org).order_by("-submitted_at", "id")[:5]
        in_progress = Order.objects.filter(
            buyer=org, status__in=["SUBMITTED", "ACCEPTED", "PREPARING", "SHIPPED", "READY_FOR_PICKUP"]
        ).count()
        to_confirm = Order.objects.filter(buyer=org, status__in=["DELIVERED", "COLLECTED"]).count()
        cart = cart_payload(request.user, org)
        start, end = services.parse_period(request.query_params)
        return Response(
            {
                "recent_orders": [order_summary(o, "BUYER", True, allowed_actions(o, ctx)) for o in recent],
                "in_progress_count": in_progress,
                "to_confirm_count": to_confirm,
                "cart_line_count": cart["line_count"],
                "cart_total_millimes": sum(g["subtotal_millimes"] for g in cart["groups"]),
                "metrics": services.order_metrics(buyer=org, start=start, end=end),
                "definitions": services.DEFINITIONS,
            }
        )


def _export_orders(ctx, params):
    org = ctx.organization
    if org.kind == "WHOLESALER":
        if not ctx.has("exports.financial"):
            raise forbidden("Export réservé au propriétaire.", code="EXPORT_FORBIDDEN")
        qs = Order.objects.filter(seller=org)
    else:
        ctx.require("reports.view")
        qs = Order.objects.filter(buyer=org)
    start, end = services.parse_period(params)
    if start:
        qs = qs.filter(submitted_at__date__gte=start)
    if end:
        qs = qs.filter(submitted_at__date__lte=end)
    if params.get("status"):
        qs = qs.filter(status__in=params["status"].split(","))
    return qs.order_by("submitted_at", "id")


class OrdersExportView(OrgAPIView):
    @extend_schema(
        parameters=PERIOD + [OpenApiParameter("status", str)],
        responses={200: OpenApiResponse(description="CSV")},
    )
    def get(self, request):
        ctx = self.ctx
        ctx.require_can_operate()
        qs = _export_orders(ctx, request.query_params)
        tz = timezone.get_current_timezone()
        rows = (
            [
                o.reference,
                timezone.localtime(o.submitted_at, tz).strftime("%Y-%m-%d %H:%M"),
                o.buyer_name,
                o.seller_name,
                o.status,
                o.payment_status,
                o.method,
                format_tnd(o.subtotal_millimes),
                o.promo_code,
                format_tnd(o.discount_millimes),
                format_tnd(o.fee_millimes),
                format_tnd(o.total_millimes),
                timezone.localtime(o.handed_over_at, tz).strftime("%Y-%m-%d") if o.handed_over_at else "",
            ]
            for o in qs.iterator()
        )
        return csv_response(
            "commandes-stocklink.csv",
            [
                "reference",
                "date",
                "acheteur",
                "vendeur",
                "etat",
                "paiement",
                "mode",
                "marchandises",
                "code_promo",
                "remise",
                "frais",
                "total",
                "date_remise",
            ],
            rows,
        )


class MetricsView(OrgAPIView):
    @extend_schema(parameters=PERIOD, responses={200: OpenApiResponse(description="Indicateurs")})
    def get(self, request):
        ctx = self.ctx
        start, end = services.parse_period(request.query_params)
        org = ctx.organization
        if org.kind == "WHOLESALER":
            ctx.require("amounts.view")
            data = services.order_metrics(seller=org, start=start, end=end)
        else:
            ctx.require("reports.view")
            data = services.order_metrics(buyer=org, start=start, end=end)
        return Response({"metrics": data, "definitions": services.DEFINITIONS})


class AdminDashboardView(AdminAPIView):
    @extend_schema(
        parameters=PERIOD + [OpenApiParameter("organization", str)],
        responses={200: OpenApiResponse(description="Administration")},
    )
    def get(self, request):
        start, end = services.parse_period(request.query_params)
        org = None
        if request.query_params.get("organization"):
            org = Organization.objects.filter(pk=request.query_params["organization"]).first()
        metrics = services.order_metrics(
            seller=org if org and org.kind == "WHOLESALER" else None,
            buyer=org if org and org.kind == "RETAILER" else None,
            start=start,
            end=end,
        )
        return Response(
            {
                "pending_reviews": Organization.objects.filter(status="PENDING_REVIEW").count(),
                "pending_products": Product.objects.filter(status="PENDING").count(),
                "open_incidents": Incident.objects.filter(status__in=["OPEN", "IN_REVIEW"]).count(),
                "pending_plan_requests": PlanRequest.objects.filter(status="PENDING").count(),
                "organizations": dict(
                    Organization.objects.values_list("status")
                    .annotate(n=Count("id"))
                    .values_list("status", "n")
                ),
                "metrics": metrics,
                "saas_revenue_millimes": services.saas_revenue(start, end),
                "definitions": services.DEFINITIONS,
            }
        )
