from django.db.models import Q
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.audit.models import AuditLog
from apps.common.errors import not_found
from apps.common.views import AdminAPIView
from apps.organizations import services
from apps.organizations.models import Membership, Organization
from apps.organizations.serializers import OrganizationSerializer, ReviewSerializer


def admin_org_data(org, detail=False):
    d = OrganizationSerializer(org).data
    d["owner_email"] = next(
        (m.user.email for m in org.memberships.all() if m.role == "OWNER" and m.status == "ACTIVE"), None
    )
    if detail:
        d["missing_fields"] = services.missing_fields(org)
        d["documents"] = [
            {
                "id": str(x.id),
                "original_name": x.original_name,
                "content_type": x.content_type,
                "size": x.size,
                "created_at": x.created_at,
            }
            for x in org.documents.order_by("created_at")
        ]
        d["members"] = [
            {"id": m.id, "email": m.user.email, "role": m.role, "status": m.status}
            for m in org.memberships.select_related("user")
        ]
        d["history"] = [
            audit_data(a)
            for a in AuditLog.objects.filter(target_type="Organization", target_id=str(org.id))[:50]
        ]
    return d


def audit_data(a):
    return {
        "id": a.id,
        "action": a.action,
        "actor": a.actor.email if a.actor_id else None,
        "target_type": a.target_type,
        "target_id": a.target_id,
        "public_reason": a.public_reason,
        "internal_note": a.internal_note,
        "data": a.data,
        "organization": str(a.organization) if a.organization_id else None,
        "created_at": a.created_at,
    }


class AdminOrganizationsView(AdminAPIView):
    @extend_schema(
        operation_id="admin_organizations_list", responses={200: OpenApiResponse(description="Entreprises")}
    )
    def get(self, request):
        qs = Organization.objects.prefetch_related("memberships__user")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("kind"):
            qs = qs.filter(kind=p["kind"])
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(
                Q(legal_name__icontains=q)
                | Q(display_name__icontains=q)
                | Q(business_id__icontains=q)
                | Q(memberships__user__email__icontains=q)
            ).distinct()
        order = ["submitted_at", "id"] if p.get("status") == "PENDING_REVIEW" else ["-created_at", "id"]
        return self.paginate(qs.order_by(*order), admin_org_data)


class AdminOrganizationDetailView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Entreprise")})
    def get(self, request, org_id):
        org = Organization.objects.prefetch_related("memberships__user").filter(pk=org_id).first()
        if not org:
            raise not_found()
        return Response(admin_org_data(org, detail=True))


class AdminOrganizationReviewView(AdminAPIView):
    @extend_schema(request=ReviewSerializer, responses={200: OpenApiResponse(description="Décision auditée")})
    def post(self, request, org_id):
        s = ReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.review(org_id, admin=request.user, **s.validated_data)
        org = Organization.objects.prefetch_related("memberships__user").get(pk=org_id)
        return Response(admin_org_data(org, detail=True))


class AdminAuditLogView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Journal d'audit")})
    def get(self, request):
        qs = AuditLog.objects.select_related("actor", "organization")
        p = request.query_params
        if p.get("action"):
            qs = qs.filter(action__icontains=p["action"])
        if p.get("organization"):
            qs = qs.filter(organization_id=p["organization"])
        if p.get("actor"):
            qs = qs.filter(actor__email__icontains=p["actor"])
        return self.paginate(qs.order_by("-created_at", "-id"), audit_data)


_ = Membership
