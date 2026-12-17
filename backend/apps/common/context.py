"""Active-organization context and role permissions.

Every request resolves the active organization from the session, then re-checks the
membership in the database (so revocations apply immediately). Unsafe requests must
carry X-Organization-Id equal to the active organization (two-tab protection, T24).
"""

from dataclasses import dataclass, field

from rest_framework.permissions import BasePermission

from apps.common.errors import conflict, forbidden
from apps.organizations.models import Membership, Organization

SESSION_KEY = "active_org_id"

R = Membership.Role
K = Organization.Kind

BUYER_PERMS = {
    "addresses.manage",
    "buy.view",
    "buy.order",
    "buy.cancel",
    "buy.receive",
    "buy.incident",
    "amounts.view",
    "messages",
    "reports.view",
}
PERMISSIONS = {
    (K.RETAILER, R.OWNER): BUYER_PERMS | {"team.manage", "org.edit"},
    (K.RETAILER, R.BUYER): set(BUYER_PERMS),
    (K.WHOLESALER, R.OWNER): {
        "org.edit",
        "team.manage",
        "shop.manage",
        "catalog.view",
        "catalog.edit",
        "prices.edit",
        "imports",
        "stock.view",
        "stock.adjust",
        "orders.view",
        "orders.process",
        "orders.prepare",
        "orders.handover",
        "orders.cancel",
        "amounts.view",
        "payments.record",
        "subscription.manage",
        "exports.financial",
        "messages",
        "incidents.handle",
        "returns.receive",
        "reports.view",
    },
    (K.WHOLESALER, R.SALES): {
        "catalog.view",
        "stock.view",
        "orders.view",
        "orders.process",
        "orders.prepare",
        "orders.handover",
        "amounts.view",
        "messages",
        "incidents.handle",
        "reports.view",
    },
    (K.WHOLESALER, R.WAREHOUSE): {
        "catalog.view",
        "stock.view",
        "stock.adjust",
        "orders.view",
        "orders.prepare",
        "orders.handover",
        "returns.receive",
    },
}


@dataclass
class OrgContext:
    user: object
    organization: Organization | None = None
    membership: Membership | None = None
    permissions: set = field(default_factory=set)

    def has(self, perm):
        return perm in self.permissions

    def require(self, perm):
        if perm not in self.permissions:
            raise forbidden()

    def require_kind(self, kind):
        if not self.organization or self.organization.kind != kind:
            raise forbidden("Cette action est réservée à un autre type d'entreprise.", code="WRONG_ORG_KIND")

    def require_approved(self):
        if not self.organization or self.organization.status != Organization.Status.APPROVED:
            raise forbidden(
                "Votre entreprise doit être approuvée pour effectuer cette action.", code="ORG_NOT_APPROVED"
            )

    def require_seller(self, perm=None):
        self.require_kind(K.WHOLESALER)
        if perm:
            self.require(perm)

    def require_buyer(self, perm=None):
        self.require_kind(K.RETAILER)
        if perm:
            self.require(perm)

    @property
    def can_operate(self):
        """Approved or suspended orgs may keep processing existing orders."""
        return self.organization is not None and self.organization.status in (
            Organization.Status.APPROVED,
            Organization.Status.SUSPENDED,
        )

    def require_can_operate(self):
        if not self.can_operate:
            raise forbidden("Votre entreprise n'est pas approuvée.", code="ORG_NOT_APPROVED")


def resolve_context(request) -> OrgContext:
    cached = getattr(request, "_org_ctx", None)
    if cached is not None:
        return cached
    user = request.user
    ctx = OrgContext(user=user)
    if user and user.is_authenticated:
        org_id = request.session.get(SESSION_KEY)
        membership = None
        if org_id:
            membership = (
                Membership.objects.select_related("organization")
                .filter(user=user, organization_id=org_id, status=Membership.Status.ACTIVE)
                .first()
            )
        if membership is None:
            # Fall back to the first active membership (and fix the session).
            membership = (
                Membership.objects.select_related("organization")
                .filter(user=user, status=Membership.Status.ACTIVE)
                .order_by("created_at")
                .first()
            )
            if membership:
                request.session[SESSION_KEY] = str(membership.organization_id)
            else:
                request.session.pop(SESSION_KEY, None)
        if membership:
            org = membership.organization
            ctx.organization = org
            ctx.membership = membership
            ctx.permissions = set(PERMISSIONS.get((org.kind, membership.role), set()))
    request._org_ctx = ctx
    return ctx


class OrgHeaderMatches(BasePermission):
    """Blocks a mutation whose X-Organization-Id differs from the authenticated active org."""

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        if not request.user or not request.user.is_authenticated:
            return True
        if getattr(view, "skip_org_header_check", False):
            return True
        ctx = resolve_context(request)
        expected = request.headers.get("X-Organization-Id")
        actual = str(ctx.organization.id) if ctx.organization else ""
        if not expected and not actual:
            return True
        if expected != actual:
            raise conflict(
                "ORG_MISMATCH",
                "L'entreprise active a changé dans un autre onglet. Rechargez la page avant de continuer.",
                {"active_organization_id": actual or None},
            )
        return True


class IsPlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        from apps.accounts.services import otp_required, otp_verified

        if not (request.user and request.user.is_authenticated and request.user.is_platform_admin):
            return False
        if otp_required(request.user) and not otp_verified(request):
            raise forbidden("Confirmez votre code de second facteur pour accéder à l'administration.", code="OTP_REQUIRED")
        return True
