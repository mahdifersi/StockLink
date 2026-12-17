from rest_framework import serializers

from apps.common.context import resolve_context
from apps.organizations.models import Membership, Organization


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(min_length=10, write_only=True)
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    kind = serializers.ChoiceField(choices=Organization.Kind.choices)
    language = serializers.ChoiceField(choices=[("fr", "fr"), ("ar", "ar")], default="fr")

    def validate_password(self, value):
        from django.contrib.auth.password_validation import validate_password

        validate_password(value)
        return value


class LoginSerializer(serializers.Serializer):
    email = serializers.CharField()
    password = serializers.CharField(write_only=True)


class TokenSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    password = serializers.CharField(write_only=True)


class TutorialSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=["RETAILER", "WHOLESALER", "PLATFORM"])
    outcome = serializers.ChoiceField(choices=["completed", "skipped"])
    seen = serializers.BooleanField(default=True)  # false: show the tour again at next visit


class OtpCodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=10)


class ActiveOrgSerializer(serializers.Serializer):
    organization_id = serializers.UUIDField()


class ProfileUpdateSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=80, required=False)
    last_name = serializers.CharField(max_length=80, required=False)
    preferred_language = serializers.ChoiceField(choices=[("fr", "fr"), ("ar", "ar")], required=False)


def org_summary(org):
    return {
        "id": str(org.id),
        "kind": org.kind,
        "status": org.status,
        "display_name": org.display_name or org.legal_name,
        "legal_name": org.legal_name,
    }


def me_payload(request):
    from apps.accounts.services import otp_state
    from apps.organizations.services import missing_fields
    from apps.subscriptions.services import usage

    user = request.user
    if not user.is_authenticated:
        return {"authenticated": False}
    ctx = resolve_context(request)
    memberships = (
        Membership.objects.select_related("organization")
        .filter(user=user, status=Membership.Status.ACTIVE)
        .order_by("created_at")
    )
    active = None
    if ctx.organization:
        org = ctx.organization
        active = {
            **org_summary(org),
            "role": ctx.membership.role,
            "permissions": sorted(ctx.permissions),
            "public_reason": org.public_reason if org.status in ("REJECTED", "SUSPENDED") else "",
            "missing_fields": missing_fields(org) if org.status in ("DRAFT", "REJECTED") else [],
            "governorate": org.governorate,
            "city": org.city,
        }
        if org.kind == Organization.Kind.WHOLESALER and org.status in ("APPROVED", "SUSPENDED"):
            u = usage(org)
            sub = u["subscription"]
            active["subscription"] = {
                "active": u["active"],
                "plan": sub.plan.name if sub else (u["last"].plan.name if u["last"] else None),
                "ends_at": (sub or u["last"]).ends_at.isoformat() if (sub or u["last"]) else None,
            }
    return {
        "authenticated": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "preferred_language": user.preferred_language,
            "email_verified": bool(user.email_verified_at),
            "is_platform_admin": user.is_platform_admin,
            "tutorials_seen": list(user.tutorials_seen or []),
            **({"otp": otp_state(request)} if user.is_platform_admin else {}),
        },
        "memberships": [{**org_summary(m.organization), "role": m.role} for m in memberships],
        "active_organization": active,
    }
