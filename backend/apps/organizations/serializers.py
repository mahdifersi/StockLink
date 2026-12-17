from rest_framework import serializers

from apps.common.geo import GOVERNORATE_CHOICES
from apps.organizations.models import Address, DeliveryRule, Invitation, Membership, Organization


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = [
            "id",
            "kind",
            "status",
            "legal_name",
            "display_name",
            "phone",
            "governorate",
            "city",
            "address_line",
            "business_id",
            "public_reason",
            "submitted_at",
            "approved_at",
            "opening_hours",
            "description",
            "pickup_enabled",
            "pickup_address",
            "pickup_lead_time_days",
            "min_order_millimes",
            "version",
        ]
        read_only_fields = fields


class RegistrationUpdateSerializer(serializers.Serializer):
    legal_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    display_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    governorate = serializers.CharField(max_length=16, required=False)
    city = serializers.CharField(max_length=80, required=False, allow_blank=True)
    address_line = serializers.CharField(max_length=240, required=False, allow_blank=True)
    business_id = serializers.CharField(max_length=40, required=False, allow_blank=True)


class ShopSettingsSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=160, required=False)
    opening_hours = serializers.CharField(max_length=240, required=False, allow_blank=True)
    description = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    pickup_enabled = serializers.BooleanField(required=False)
    pickup_address = serializers.CharField(max_length=240, required=False, allow_blank=True)
    pickup_lead_time_days = serializers.IntegerField(min_value=0, max_value=60, required=False)
    min_order_millimes = serializers.IntegerField(min_value=0, required=False)
    version = serializers.IntegerField()


class MemberSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email")
    full_name = serializers.CharField(source="user.full_name")

    class Meta:
        model = Membership
        fields = ["id", "email", "full_name", "role", "status", "created_at"]


class InvitationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invitation
        fields = ["id", "email", "role", "status", "expires_at", "created_at"]


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    password = serializers.CharField(required=False, write_only=True, allow_blank=True)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=80)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=80)


class AddressSerializer(serializers.ModelSerializer):
    governorate = serializers.ChoiceField(choices=GOVERNORATE_CHOICES)

    class Meta:
        model = Address
        fields = [
            "id",
            "label",
            "recipient_name",
            "phone",
            "governorate",
            "city",
            "line",
            "is_default",
            "version",
        ]
        read_only_fields = ["id", "version"]


class DeliveryRuleSerializer(serializers.ModelSerializer):
    governorate = serializers.ChoiceField(choices=GOVERNORATE_CHOICES)
    free_threshold_millimes = serializers.IntegerField(min_value=0, allow_null=True, required=False)
    min_order_millimes = serializers.IntegerField(min_value=0)
    fee_millimes = serializers.IntegerField(min_value=0)

    class Meta:
        model = DeliveryRule
        fields = [
            "id",
            "governorate",
            "city",
            "min_order_millimes",
            "fee_millimes",
            "free_threshold_millimes",
            "lead_time_days",
            "is_active",
            "version",
        ]
        read_only_fields = ["id", "version", "is_active"]


class ReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["APPROVE", "REJECT", "SUSPEND", "REINSTATE"])
    public_reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    internal_note = serializers.CharField(required=False, allow_blank=True, max_length=4000)
