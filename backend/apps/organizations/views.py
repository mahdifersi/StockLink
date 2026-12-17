from django.contrib.auth import login
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.serializers import me_payload
from apps.audit.models import audit
from apps.common.context import SESSION_KEY, OrgHeaderMatches
from apps.common.errors import conflict, forbidden, invalid, not_found
from apps.common.geo import GOVERNORATES, PhoneFormatError, normalize_city, normalize_tn_phone
from apps.common.uploads import private_file_response, validate_and_store
from apps.common.views import OrgAPIView
from apps.organizations import services
from apps.organizations.models import (
    Address,
    DeliveryRule,
    Invitation,
    Membership,
    Organization,
    OrganizationDocument,
)
from apps.organizations.serializers import (
    AcceptInvitationSerializer,
    AddressSerializer,
    DeliveryRuleSerializer,
    InvitationSerializer,
    InviteSerializer,
    MemberSerializer,
    OrganizationSerializer,
    RegistrationUpdateSerializer,
    ShopSettingsSerializer,
)
from apps.pricing.delivery import resolve_delivery


class GovernoratesView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: OpenApiResponse(description="Liste des gouvernorats")})
    def get(self, request):
        return Response([{"code": c, "name_fr": fr, "name_ar": ar} for c, fr, ar in GOVERNORATES])


class CurrentOrganizationView(OrgAPIView):
    @extend_schema(responses={200: OrganizationSerializer})
    def get(self, request):
        org = self.ctx.organization
        if not org:
            raise not_found()
        data = OrganizationSerializer(org).data
        data["missing_fields"] = services.missing_fields(org)
        data["documents"] = [
            {"id": str(d.id), "original_name": d.original_name, "size": d.size, "created_at": d.created_at}
            for d in org.documents.order_by("created_at")
        ]
        return Response(data)

    @extend_schema(request=RegistrationUpdateSerializer, responses={200: OrganizationSerializer})
    def patch(self, request):
        ctx = self.ctx
        ctx.require("org.edit")
        s = RegistrationUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        org = services.update_registration(ctx.organization, s.validated_data, request.user)
        data = OrganizationSerializer(org).data
        data["missing_fields"] = services.missing_fields(org)
        return Response(data)


class SubmitOrganizationView(OrgAPIView):
    @extend_schema(request=None, responses={200: OrganizationSerializer})
    def post(self, request):
        self.ctx.require("org.edit")
        org = services.submit_for_review(self.ctx.organization, request.user)
        return Response(OrganizationSerializer(org).data)


class ShopSettingsView(OrgAPIView):
    @extend_schema(request=ShopSettingsSerializer, responses={200: OrganizationSerializer})
    def patch(self, request):
        ctx = self.ctx
        ctx.require_seller("shop.manage")
        s = ShopSettingsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=ctx.organization.pk)
            if org.version != data.pop("version"):
                raise conflict(
                    "VERSION_CONFLICT",
                    "Les réglages ont changé. Actualisez la page.",
                    {"current_version": org.version},
                )
            if data.get("pickup_enabled") and not (data.get("pickup_address") or org.pickup_address):
                raise invalid(
                    "PICKUP_ADDRESS_REQUIRED",
                    "Indiquez l'adresse de retrait.",
                    {"fields": {"pickup_address": ["REQUIRED"]}},
                )
            for k, v in data.items():
                setattr(org, k, v)
            org.version += 1
            org.save()
            audit(request.user, "SHOP_SETTINGS_UPDATED", org, organization=org, fields=sorted(data))
        return Response(OrganizationSerializer(org).data)


class DocumentsView(OrgAPIView):
    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary"}},
            }
        },
        responses={201: None},
    )
    def post(self, request):
        ctx = self.ctx
        ctx.require("org.edit")
        if ctx.organization.status not in services.EDITABLE_STATUSES:
            raise conflict("NOT_EDITABLE", "Le dossier ne peut plus être modifié.")
        f = request.FILES.get("file")
        if not f:
            raise invalid("FILE_REQUIRED", "Fichier manquant.")
        meta = validate_and_store(f, f"org_documents/{ctx.organization.id}")
        doc = OrganizationDocument.objects.create(
            organization=ctx.organization, uploaded_by=request.user, **meta
        )
        return Response({"id": str(doc.id), "original_name": doc.original_name, "size": doc.size}, status=201)


class DocumentDownloadView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Fichier privé")})
    def get(self, request, doc_id):
        ctx = self.ctx
        doc = OrganizationDocument.objects.filter(pk=doc_id).first()
        if not doc:
            raise not_found()
        if request.user.is_platform_admin:
            audit(request.user, "DOCUMENT_VIEWED", doc, organization=doc.organization)
        elif not (ctx.organization and doc.organization_id == ctx.organization.id and ctx.has("org.edit")):
            raise not_found()
        return private_file_response(doc.storage_name, doc.content_type, doc.original_name)


class MembersView(OrgAPIView):
    @extend_schema(responses={200: MemberSerializer(many=True)})
    def get(self, request):
        ctx = self.ctx
        ctx.require("team.manage")
        qs = (
            Membership.objects.select_related("user")
            .filter(organization=ctx.organization)
            .order_by("created_at")
        )
        invitations = Invitation.objects.filter(
            organization=ctx.organization, status=Invitation.Status.PENDING
        )
        return Response(
            {
                "members": MemberSerializer(qs, many=True).data,
                "invitations": [
                    {**InvitationSerializer(i).data, "expired": i.expires_at <= timezone.now()}
                    for i in invitations
                ],
            }
        )


class MemberDetailView(OrgAPIView):
    @extend_schema(request=None, responses={200: MemberSerializer})
    def patch(self, request, membership_id):
        self.ctx.require("team.manage")
        m = services.change_role(self.ctx.organization, membership_id, request.data.get("role"), request.user)
        return Response(MemberSerializer(m).data)


class MemberRevokeView(OrgAPIView):
    @extend_schema(request=None, responses={200: MemberSerializer})
    def post(self, request, membership_id):
        self.ctx.require("team.manage")
        m = services.revoke_member(self.ctx.organization, membership_id, request.user)
        return Response(MemberSerializer(m).data)


class TransferOwnershipView(OrgAPIView):
    @extend_schema(request=None, responses={200: MemberSerializer})
    def post(self, request):
        ctx = self.ctx
        ctx.require("team.manage")
        if ctx.membership.role != Membership.Role.OWNER:
            raise forbidden()
        m = services.transfer_ownership(
            ctx.organization, request.data.get("membership_id"), request.user, ctx.membership
        )
        return Response(MemberSerializer(m).data)


class InvitationsView(OrgAPIView):
    @extend_schema(request=InviteSerializer, responses={201: InvitationSerializer})
    def post(self, request):
        ctx = self.ctx
        ctx.require("team.manage")
        ctx.require_approved()
        s = InviteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        inv, _raw = services.invite(ctx.organization, actor=request.user, **s.validated_data)
        return Response(InvitationSerializer(inv).data, status=201)


class InvitationRevokeView(OrgAPIView):
    @extend_schema(request=None, responses={200: InvitationSerializer})
    def post(self, request, invitation_id):
        self.ctx.require("team.manage")
        inv = services.revoke_invitation(self.ctx.organization, invitation_id, request.user)
        return Response(InvitationSerializer(inv).data)


class InvitationLookupView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: OpenApiResponse(description="Invitation")})
    def get(self, request):
        inv = services.lookup_invitation(request.query_params.get("token", ""))
        from apps.accounts.models import User

        return Response(
            {
                "email": inv.email,
                "role": inv.role,
                "organization_name": str(inv.organization),
                "organization_kind": inv.organization.kind,
                "account_exists": User.objects.filter(email=inv.email).exists(),
                "expires_at": inv.expires_at,
            }
        )


class InvitationAcceptView(APIView):
    permission_classes = [AllowAny, OrgHeaderMatches]
    skip_org_header_check = True

    @extend_schema(
        request=AcceptInvitationSerializer, responses={200: OpenApiResponse(description="Contexte")}
    )
    def post(self, request):
        s = AcceptInvitationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user, membership = services.accept_invitation(
            d["token"],
            user=request.user if request.user.is_authenticated else None,
            password=d.get("password"),
            first_name=d.get("first_name", ""),
            last_name=d.get("last_name", ""),
        )
        if not request.user.is_authenticated:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session[SESSION_KEY] = str(membership.organization_id)
        request._request._org_ctx = None
        return Response(me_payload(request))


class AddressesView(OrgAPIView):
    @extend_schema(responses={200: AddressSerializer(many=True)})
    def get(self, request):
        ctx = self.ctx
        if not ctx.organization:
            raise not_found()
        qs = Address.objects.filter(organization=ctx.organization, archived_at__isnull=True).order_by(
            "-is_default", "label"
        )
        return Response(AddressSerializer(qs, many=True).data)

    @extend_schema(request=AddressSerializer, responses={201: AddressSerializer})
    def post(self, request):
        ctx = self.ctx
        ctx.require_buyer("addresses.manage")
        s = AddressSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = _clean_address(s.validated_data)
        with transaction.atomic():
            if (
                data.get("is_default")
                or not Address.objects.filter(
                    organization=ctx.organization, archived_at__isnull=True
                ).exists()
            ):
                Address.objects.filter(organization=ctx.organization).update(is_default=False)
                data["is_default"] = True
            addr = Address.objects.create(organization=ctx.organization, **data)
        return Response(AddressSerializer(addr).data, status=201)


def _clean_address(data):
    try:
        data["phone"] = normalize_tn_phone(data["phone"])
    except PhoneFormatError:
        raise invalid("VALIDATION_ERROR", "Téléphone invalide.", {"fields": {"phone": ["INVALID_TN_PHONE"]}})
    data["city"] = data["city"].strip()
    return data


class AddressDetailView(OrgAPIView):
    def _get(self, address_id):
        ctx = self.ctx
        ctx.require_buyer("addresses.manage")
        addr = Address.objects.filter(
            organization=ctx.organization, pk=address_id, archived_at__isnull=True
        ).first()
        if not addr:
            raise not_found()
        return addr

    @extend_schema(request=AddressSerializer, responses={200: AddressSerializer})
    def patch(self, request, address_id):
        addr = self._get(address_id)
        s = AddressSerializer(addr, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        if "phone" in data:
            data = _clean_address({**{"phone": addr.phone, "city": addr.city}, **data})
        with transaction.atomic():
            if data.get("is_default"):
                Address.objects.filter(organization=addr.organization).update(is_default=False)
            for k, v in data.items():
                setattr(addr, k, v)
            addr.version += 1
            addr.save()
        return Response(AddressSerializer(addr).data)

    @extend_schema(responses={204: None})
    def delete(self, request, address_id):
        addr = self._get(address_id)
        addr.archived_at = timezone.now()  # archived, never deleted: orders keep their snapshot
        addr.is_default = False
        addr.save()
        return Response(status=204)


class DeliveryRulesView(OrgAPIView):
    @extend_schema(responses={200: DeliveryRuleSerializer(many=True)})
    def get(self, request):
        ctx = self.ctx
        ctx.require_seller()
        qs = DeliveryRule.objects.filter(seller=ctx.organization, is_active=True).order_by(
            "governorate", "city"
        )
        return Response(DeliveryRuleSerializer(qs, many=True).data)

    @extend_schema(request=DeliveryRuleSerializer, responses={201: DeliveryRuleSerializer})
    def post(self, request):
        ctx = self.ctx
        ctx.require_seller("shop.manage")
        s = DeliveryRuleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        data["city"] = normalize_city(data.get("city", ""))
        _validate_rule(data)
        try:
            with transaction.atomic():
                rule = DeliveryRule.objects.create(seller=ctx.organization, **data)
                audit(request.user, "DELIVERY_RULE_CREATED", rule, organization=ctx.organization)
        except IntegrityError:
            raise conflict("RULE_CONFLICT", "Une règle existe déjà pour cette zone.")
        return Response(DeliveryRuleSerializer(rule).data, status=201)


def _validate_rule(data):
    free = data.get("free_threshold_millimes")
    if free is not None and free < data.get("min_order_millimes", 0):
        raise invalid(
            "VALIDATION_ERROR",
            "Le seuil de gratuité doit être supérieur au minimum.",
            {"fields": {"free_threshold_millimes": ["BELOW_MINIMUM"]}},
        )


class DeliveryRuleDetailView(OrgAPIView):
    @extend_schema(request=DeliveryRuleSerializer, responses={200: DeliveryRuleSerializer})
    def patch(self, request, rule_id):
        ctx = self.ctx
        ctx.require_seller("shop.manage")
        with transaction.atomic():
            rule = (
                DeliveryRule.objects.select_for_update()
                .filter(seller=ctx.organization, pk=rule_id, is_active=True)
                .first()
            )
            if not rule:
                raise not_found()
            if int(request.data.get("version", -1)) != rule.version:
                raise conflict(
                    "VERSION_CONFLICT", "La règle a changé. Actualisez.", {"current_version": rule.version}
                )
            s = DeliveryRuleSerializer(rule, data=request.data, partial=True)
            s.is_valid(raise_exception=True)
            data = dict(s.validated_data)
            if "city" in data:
                data["city"] = normalize_city(data["city"])
            merged = {
                "min_order_millimes": rule.min_order_millimes,
                "free_threshold_millimes": rule.free_threshold_millimes,
                **data,
            }
            _validate_rule(merged)
            for k, v in data.items():
                setattr(rule, k, v)
            rule.version += 1
            try:
                with transaction.atomic():
                    rule.save()
            except IntegrityError:
                raise conflict("RULE_CONFLICT", "Une règle existe déjà pour cette zone.")
        return Response(DeliveryRuleSerializer(rule).data)

    @extend_schema(responses={204: None})
    def delete(self, request, rule_id):
        ctx = self.ctx
        ctx.require_seller("shop.manage")
        rule = DeliveryRule.objects.filter(seller=ctx.organization, pk=rule_id, is_active=True).first()
        if not rule:
            raise not_found()
        rule.is_active = False  # deactivated, kept for history
        rule.save()
        audit(request.user, "DELIVERY_RULE_DISABLED", rule, organization=ctx.organization)
        return Response(status=204)


class DeliveryPreviewView(OrgAPIView):
    """Fee preview for a test address and a goods subtotal."""

    @extend_schema(responses={200: OpenApiResponse(description="Aperçu des frais")})
    def get(self, request):
        from apps.pricing.engine import group_totals

        ctx = self.ctx
        ctx.require_seller()
        method = request.query_params.get("method", "DELIVERY")
        try:
            subtotal = int(request.query_params.get("subtotal_millimes", "0"))
        except ValueError:
            raise invalid("VALIDATION_ERROR", "Montant invalide.")
        terms, error = resolve_delivery(
            ctx.organization,
            method,
            request.query_params.get("governorate"),
            request.query_params.get("city", ""),
        )
        if error:
            return Response(
                {"available": False, "error": error, "pickup_enabled": ctx.organization.pickup_enabled}
            )
        totals = group_totals(subtotal, terms)
        return Response({"available": True, "lead_time_days": terms.lead_time_days, **totals.__dict__})
