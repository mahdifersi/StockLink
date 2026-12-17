import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.immutable import ImmutableModel


class Order(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED"
        ACCEPTED = "ACCEPTED"
        REJECTED = "REJECTED"
        CANCELLED = "CANCELLED"
        EXPIRED = "EXPIRED"
        PREPARING = "PREPARING"
        SHIPPED = "SHIPPED"
        READY_FOR_PICKUP = "READY_FOR_PICKUP"
        DELIVERED = "DELIVERED"
        COLLECTED = "COLLECTED"
        COMPLETED = "COMPLETED"

    class PaymentStatus(models.TextChoices):
        UNPAID = "UNPAID"
        PAID = "PAID"
        REFUNDED = "REFUNDED"

    class Method(models.TextChoices):
        DELIVERY = "DELIVERY"
        PICKUP = "PICKUP"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=24, unique=True)
    checkout_group = models.ForeignKey(
        "checkout.CheckoutGroup", on_delete=models.PROTECT, related_name="orders"
    )
    buyer = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="purchases"
    )
    seller = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="sales")
    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED)
    payment_status = models.CharField(
        max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID
    )
    method = models.CharField(max_length=10, choices=Method.choices)
    # Frozen snapshots
    buyer_name = models.CharField(max_length=160)
    seller_name = models.CharField(max_length=160)
    recipient_name = models.CharField(max_length=120, blank=True)
    recipient_phone = models.CharField(max_length=16, blank=True)
    ship_governorate = models.CharField(max_length=16, blank=True)
    ship_city = models.CharField(max_length=80, blank=True)
    ship_line = models.CharField(max_length=240, blank=True)
    pickup_address = models.CharField(max_length=240, blank=True)
    lead_time_days = models.PositiveSmallIntegerField(default=1)
    subtotal_millimes = models.BigIntegerField()
    fee_millimes = models.BigIntegerField()
    # Wholesaler promo code applied to the goods (frozen at checkout); total = subtotal - discount + fee.
    promo_code = models.CharField(max_length=32, blank=True)
    discount_millimes = models.BigIntegerField(default=0)
    total_millimes = models.BigIntegerField()
    accept_deadline = models.DateTimeField()
    submitted_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    handed_over_at = models.DateTimeField(null=True, blank=True)  # declared delivery or pickup handover
    completed_at = models.DateTimeField(null=True, blank=True)
    closed_reason = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["checkout_group", "seller"], name="uniq_order_group_seller"),
            models.CheckConstraint(
                condition=Q(subtotal_millimes__gte=0) & Q(fee_millimes__gte=0), name="order_amounts_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(discount_millimes__gte=0) & Q(discount_millimes__lte=models.F("subtotal_millimes")),
                name="order_discount_within_subtotal",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_millimes=models.F("subtotal_millimes")
                    - models.F("discount_millimes")
                    + models.F("fee_millimes")
                ),
                name="order_total_consistent",
            ),
        ]
        indexes = [
            models.Index(fields=["seller", "status", "submitted_at"], name="order_seller_status_date"),
            models.Index(fields=["buyer", "submitted_at"], name="order_buyer_date"),
            models.Index(
                fields=["accept_deadline"], condition=Q(status="SUBMITTED"), name="order_submitted_deadline"
            ),
        ]


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="items")
    offer = models.ForeignKey("catalog.SellerOffer", on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    sku = models.CharField(max_length=64)
    product_name_fr = models.CharField(max_length=160)
    product_name_ar = models.CharField(max_length=160, blank=True)
    variant = models.CharField(max_length=80, blank=True)
    sale_unit = models.CharField(max_length=8)
    pieces_per_unit = models.PositiveIntegerField()
    qty = models.PositiveIntegerField()
    unit_price_millimes = models.BigIntegerField()
    tier_min_qty = models.PositiveIntegerField(null=True)
    line_total_millimes = models.BigIntegerField()
    returned_qty = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(qty__gte=1), name="order_item_qty_gte_1")]


class OrderEvent(ImmutableModel):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="events")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    actor_organization = models.ForeignKey(
        "organizations.Organization", null=True, on_delete=models.PROTECT, related_name="+"
    )
    comment = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class PaymentEvent(ImmutableModel):
    """Declared by the seller owner. A declaration, not a bank transaction."""

    class Kind(models.TextChoices):
        PAYMENT = "PAYMENT"
        REFUND = "REFUND"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payment_events")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount_millimes = models.BigIntegerField()
    method = models.CharField(max_length=20)
    reference = models.CharField(max_length=80, blank=True)
    occurred_on = models.DateField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount_millimes__gt=0), name="payment_amount_gt_0"),
            models.UniqueConstraint(fields=["order", "kind"], name="uniq_payment_kind_per_order"),
        ]


class Incident(models.Model):
    class Kind(models.TextChoices):
        MISSING = "MISSING"
        LATE = "LATE"
        DAMAGED = "DAMAGED"
        WRONG_QTY = "WRONG_QTY"

    class Status(models.TextChoices):
        OPEN = "OPEN"
        IN_REVIEW = "IN_REVIEW"
        RESOLVED = "RESOLVED"
        CLOSED = "CLOSED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="incidents")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    description = models.TextField(max_length=4000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    decision = models.TextField(blank=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    admin_intervention = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]


class IncidentLine(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="lines")
    order_item = models.ForeignKey(OrderItem, on_delete=models.PROTECT, related_name="+")
    qty = models.PositiveIntegerField()


class IncidentMessage(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    author_organization = models.ForeignKey(
        "organizations.Organization", null=True, on_delete=models.PROTECT, related_name="+"
    )
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class IncidentAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="attachments")
    original_name = models.CharField(max_length=200)
    storage_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=60)
    size = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class ReturnReceipt(ImmutableModel):
    """Seller confirms what physically came back; only resaleable units are restocked."""

    order_item = models.ForeignKey(OrderItem, on_delete=models.PROTECT, related_name="return_receipts")
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    qty_received = models.PositiveIntegerField()
    qty_resaleable = models.PositiveIntegerField()
    comment = models.CharField(max_length=240, blank=True)
    client_key = models.CharField(max_length=100, unique=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(qty_resaleable__lte=models.F("qty_received")), name="resaleable_lte_received"
            ),
            models.CheckConstraint(condition=Q(qty_received__gte=1), name="return_qty_gte_1"),
        ]
