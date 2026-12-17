from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import audit
from apps.common.errors import conflict, invalid, not_found
from apps.common.views import AdminAPIView, OrgAPIView
from apps.organizations.models import Organization
from apps.subscriptions import services
from apps.subscriptions.models import Plan, PlanRequest, Subscription, SubscriptionReceipt


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            "id",
            "code",
            "name",
            "monthly_price_millimes",
            "max_published_offers",
            "max_active_members",
            "duration_days",
            "is_trial",
            "is_active",
            "position",
        ]
        read_only_fields = ["id"]


def sub_data(s):
    if not s:
        return None
    try:
        receipt = s.receipt
    except SubscriptionReceipt.DoesNotExist:
        receipt = None
    return {
        "id": str(s.id),
        "plan": PlanSerializer(s.plan).data,
        "status": s.status,
        "starts_at": s.starts_at,
        "ends_at": s.ends_at,
        "expired": s.ends_at <= timezone.now(),
        "receipt": {
            "number": receipt.number,
            "amount_millimes": receipt.amount_millimes,
            "paid_at": receipt.paid_at,
            "method": receipt.method,
            "reference": receipt.reference,
        }
        if receipt
        else None,
    }


def request_data(r):
    return {
        "id": str(r.id),
        "plan": PlanSerializer(r.plan).data,
        "status": r.status,
        "created_at": r.created_at,
        "decided_at": r.decided_at,
        "decision_reason": r.decision_reason,
        "keep_offer_ids": r.keep_offer_ids,
        "keep_membership_ids": r.keep_membership_ids,
        "organization": {"id": str(r.organization_id), "name": str(r.organization)},
    }


class PlansView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: PlanSerializer(many=True)})
    def get(self, request):
        return Response(PlanSerializer(Plan.objects.filter(is_active=True), many=True).data)


class SellerSubscriptionView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Plan, consommation, échéances")})
    def get(self, request):
        ctx = self.ctx
        ctx.require_seller("subscription.manage")
        org = ctx.organization
        u = services.usage(org)
        history = Subscription.objects.select_related("plan").filter(organization=org).order_by("-starts_at")
        pending = (
            PlanRequest.objects.select_related("plan", "organization")
            .filter(organization=org, status="PENDING")
            .first()
        )
        current = u["subscription"]
        return Response(
            {
                "active": u["active"],
                "current": sub_data(current),
                "last": sub_data(u["last"]),
                "usage": {
                    "published_offers": u["published_offers"],
                    "active_members": u["active_members"],
                    "max_published_offers": current.plan.max_published_offers if current else 0,
                    "max_active_members": current.plan.max_active_members if current else 0,
                },
                "history": [sub_data(s) for s in history],
                "pending_request": request_data(pending) if pending else None,
                "requests": [
                    request_data(r)
                    for r in PlanRequest.objects.select_related("plan", "organization").filter(
                        organization=org
                    )[:20]
                ],
                "plans": PlanSerializer(Plan.objects.filter(is_active=True, is_trial=False), many=True).data,
                "trial_used": bool(org.trial_started_at),
            }
        )


class PlanRequestCreateSerializer(serializers.Serializer):
    plan_code = serializers.CharField()
    keep_offer_ids = serializers.ListField(child=serializers.UUIDField(), required=False)
    keep_membership_ids = serializers.ListField(child=serializers.IntegerField(), required=False)


class PlanRequestsView(OrgAPIView):
    @extend_schema(
        request=PlanRequestCreateSerializer, responses={201: OpenApiResponse(description="Demande")}
    )
    def post(self, request):
        ctx = self.ctx
        ctx.require_seller("subscription.manage")
        ctx.require_can_operate()
        s = PlanRequestCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        plan = Plan.objects.filter(code=s.validated_data["plan_code"]).first()
        if not plan:
            raise invalid("PLAN_UNAVAILABLE", "Formule inconnue.")
        req = services.create_plan_request(
            org=ctx.organization,
            plan=plan,
            user=request.user,
            keep_offer_ids=s.validated_data.get("keep_offer_ids"),
            keep_membership_ids=s.validated_data.get("keep_membership_ids"),
        )
        audit(request.user, "PLAN_REQUESTED", req, organization=ctx.organization, plan=plan.code)
        return Response(request_data(req), status=201)


class PlanRequestCancelView(OrgAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Demande annulée")})
    def post(self, request, request_id):
        ctx = self.ctx
        ctx.require_seller("subscription.manage")
        req = PlanRequest.objects.filter(organization=ctx.organization, pk=request_id).first()
        if not req:
            raise not_found()
        if req.status != PlanRequest.Status.PENDING:
            raise conflict("REQUEST_NOT_PENDING", "Demande déjà traitée.")
        req.status = PlanRequest.Status.CANCELLED
        req.save()
        return Response(request_data(req))


class AdminPlansView(AdminAPIView):
    @extend_schema(responses={200: PlanSerializer(many=True)})
    def get(self, request):
        return Response(PlanSerializer(Plan.objects.all(), many=True).data)

    @extend_schema(request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request):
        s = PlanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        plan = s.save()
        audit(request.user, "PLAN_CREATED", plan, data=s.data)
        return Response(PlanSerializer(plan).data, status=201)


class AdminPlanDetailView(AdminAPIView):
    @extend_schema(request=PlanSerializer, responses={200: PlanSerializer})
    def patch(self, request, plan_id):
        plan = Plan.objects.filter(pk=plan_id).first()
        if not plan:
            raise not_found()
        before = PlanSerializer(plan).data
        s = PlanSerializer(plan, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit(request.user, "PLAN_UPDATED", plan, before=before, after=s.data)
        return Response(s.data)


class AdminPlanRequestsView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Demandes")})
    def get(self, request):
        qs = PlanRequest.objects.select_related("plan", "organization")
        st = request.query_params.get("status", "PENDING")
        if st:
            qs = qs.filter(status=st)
        return self.paginate(qs.order_by("created_at", "id"), request_data)


class AdminPlanRequestDecisionView(AdminAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Décision")})
    def post(self, request, request_id):
        decision = request.data.get("decision")
        if decision == "ACTIVATE":
            sub = services.activate_plan_request(
                request_id=request_id,
                admin=request.user,
                paid_at=request.data.get("paid_at") or None,
                method=request.data.get("method", "VIREMENT"),
                reference=request.data.get("reference", ""),
            )
            return Response(sub_data(sub))
        if decision == "REJECT":
            req = PlanRequest.objects.filter(pk=request_id, status="PENDING").first()
            if not req:
                raise not_found()
            if not (request.data.get("reason") or "").strip():
                raise invalid("REASON_REQUIRED", "Motif obligatoire.")
            req.status = PlanRequest.Status.REJECTED
            req.decision_reason = request.data["reason"].strip()
            req.decided_by = request.user
            req.decided_at = timezone.now()
            req.save()
            audit(
                request.user,
                "PLAN_REQUEST_REJECTED",
                req,
                organization=req.organization,
                public_reason=req.decision_reason,
            )
            return Response(request_data(req))
        raise invalid("INVALID_DECISION", "Décision invalide.")


class AdminRenewView(AdminAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Période créée")})
    def post(self, request, org_id):
        org = Organization.objects.filter(pk=org_id, kind="WHOLESALER").first()
        plan = Plan.objects.filter(code=request.data.get("plan_code"), is_active=True).first()
        if not org or not plan:
            raise not_found()
        sub = services.renew_subscription(
            org=org,
            plan=plan,
            admin=request.user,
            method=request.data.get("method", "ESPECES"),
            reference=request.data.get("reference", ""),
        )
        return Response(sub_data(sub))


class AdminSubscriptionsView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Abonnements")})
    def get(self, request):
        qs = Subscription.objects.select_related("plan", "organization").order_by("-starts_at", "id")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("organization"):
            qs = qs.filter(organization_id=request.query_params["organization"])
        return self.paginate(
            qs,
            lambda s: {
                **sub_data(s),
                "organization": {"id": str(s.organization_id), "name": str(s.organization)},
            },
        )
