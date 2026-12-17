import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class PromoCode(models.Model):
    """Discount code created by a wholesaler for its own orders (goods only, never delivery fees)."""

    class Kind(models.TextChoices):
        PERCENT = "PERCENT"
        AMOUNT = "AMOUNT"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="promo_codes"
    )
    code = models.CharField(max_length=32)  # stored upper-case, compared case-insensitively
    description = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    percent_bp = models.PositiveIntegerField(null=True, blank=True)  # basis points: 1000 = 10 %
    amount_millimes = models.BigIntegerField(null=True, blank=True)
    min_subtotal_millimes = models.BigIntegerField(default=0)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    max_uses = models.PositiveIntegerField(null=True, blank=True)  # all retailers together
    max_uses_per_buyer = models.PositiveIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seller", "code"], name="uniq_seller_promo_code"),
            models.CheckConstraint(
                condition=(
                    Q(kind="PERCENT", percent_bp__gte=1, percent_bp__lte=9000, amount_millimes__isnull=True)
                    | Q(kind="AMOUNT", amount_millimes__gt=0, percent_bp__isnull=True)
                ),
                name="promo_value_matches_kind",
            ),
            models.CheckConstraint(
                condition=Q(min_subtotal_millimes__gte=0), name="promo_min_subtotal_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(starts_at__isnull=True)
                | Q(ends_at__isnull=True)
                | Q(ends_at__gt=models.F("starts_at")),
                name="promo_period_ordered",
            ),
        ]

    def __str__(self):
        return self.code


class PromoRedemption(models.Model):
    """One use of a code by an order. Uses of rejected, cancelled or expired orders no longer count."""

    promo = models.ForeignKey(PromoCode, on_delete=models.PROTECT, related_name="redemptions")
    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT, related_name="promo_redemption")
    buyer = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="+")
    discount_millimes = models.BigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["promo", "buyer"])]
        constraints = [
            models.CheckConstraint(condition=Q(discount_millimes__gt=0), name="redemption_discount_gt_0")
        ]
