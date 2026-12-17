import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.geo import GOVERNORATE_CHOICES


class Organization(models.Model):
    class Kind(models.TextChoices):
        RETAILER = "RETAILER"
        WHOLESALER = "WHOLESALER"

    class Status(models.TextChoices):
        DRAFT = "DRAFT"
        PENDING_REVIEW = "PENDING_REVIEW"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"
        SUSPENDED = "SUSPENDED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    legal_name = models.CharField(max_length=160, blank=True)
    display_name = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=16, blank=True)
    governorate = models.CharField(max_length=16, choices=GOVERNORATE_CHOICES, blank=True)
    city = models.CharField(max_length=80, blank=True)
    address_line = models.CharField(max_length=240, blank=True)
    business_id = models.CharField(max_length=40, blank=True, help_text="Matricule fiscal / RNE")
    public_reason = models.TextField(blank=True, help_text="Motif communicable (refus/suspension)")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    trial_started_at = models.DateTimeField(null=True, blank=True)
    # Shop settings (wholesalers)
    logo = models.ImageField(upload_to="logos/", blank=True)
    opening_hours = models.CharField(max_length=240, blank=True)
    description = models.TextField(blank=True)
    pickup_enabled = models.BooleanField(default=False)
    pickup_address = models.CharField(max_length=240, blank=True)
    pickup_lead_time_days = models.PositiveSmallIntegerField(default=1)
    min_order_millimes = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        indexes = [models.Index(fields=["kind", "status"])]
        constraints = [
            models.CheckConstraint(condition=Q(min_order_millimes__gte=0), name="org_min_order_gte_0")
        ]

    def __str__(self):
        return self.display_name or self.legal_name or str(self.id)

    @property
    def is_seller(self):
        return self.kind == self.Kind.WHOLESALER

    @property
    def is_approved(self):
        return self.status == self.Status.APPROVED


class Membership(models.Model):
    class Role(models.TextChoices):
        OWNER = "OWNER"
        BUYER = "BUYER"  # retailer purchaser
        SALES = "SALES"  # wholesaler commercial
        WAREHOUSE = "WAREHOUSE"  # wholesaler magasinier

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE"
        REVOKED = "REVOKED"
        SUSPENDED_BY_PLAN = "SUSPENDED_BY_PLAN"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="memberships")
    role = models.CharField(max_length=12, choices=Role.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "organization"], name="uniq_membership")]
        indexes = [models.Index(fields=["organization", "status"])]


ROLES_BY_KIND = {
    Organization.Kind.RETAILER: {Membership.Role.OWNER, Membership.Role.BUYER},
    Organization.Kind.WHOLESALER: {Membership.Role.OWNER, Membership.Role.SALES, Membership.Role.WAREHOUSE},
}


class Invitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING"
        ACCEPTED = "ACCEPTED"
        REVOKED = "REVOKED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="invitations")
    email = models.EmailField()
    role = models.CharField(max_length=12, choices=Membership.Role.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Address(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="addresses")
    label = models.CharField(max_length=80)
    recipient_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16)
    governorate = models.CharField(max_length=16, choices=GOVERNORATE_CHOICES)
    city = models.CharField(max_length=80)
    line = models.CharField(max_length=240)
    is_default = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)


def private_document_path(instance, filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"org_documents/{instance.organization_id}/{uuid.uuid4().hex}.{ext}"


class OrganizationDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="documents")
    kind = models.CharField(max_length=30, default="BUSINESS_REGISTRATION")
    original_name = models.CharField(max_length=200)
    storage_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=60)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class DeliveryRule(models.Model):
    """Seller delivery zone. A city rule overrides the governorate rule (city='' means whole governorate)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="delivery_rules")
    governorate = models.CharField(max_length=16, choices=GOVERNORATE_CHOICES)
    city = models.CharField(
        max_length=80, blank=True, help_text="normalised lower-case; blank = whole governorate"
    )
    min_order_millimes = models.BigIntegerField(default=0)
    fee_millimes = models.BigIntegerField(default=0)
    free_threshold_millimes = models.BigIntegerField(null=True, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["seller", "governorate", "city"],
                condition=Q(is_active=True),
                name="uniq_active_delivery_rule",
            ),
            models.CheckConstraint(
                condition=Q(min_order_millimes__gte=0) & Q(fee_millimes__gte=0),
                name="delivery_rule_amounts_gte_0",
            ),
        ]

    def save(self, *args, **kwargs):
        from apps.common.geo import normalize_city

        self.city = normalize_city(self.city)
        super().save(*args, **kwargs)
