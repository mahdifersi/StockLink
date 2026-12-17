from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.common.immutable import ImmutableModel


class InventoryBalance(models.Model):
    offer = models.OneToOneField("catalog.SellerOffer", on_delete=models.PROTECT, related_name="balance")
    physical_qty = models.IntegerField(default=0)
    reserved_qty = models.IntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    low_stock_alerted = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(reserved_qty__gte=0), name="reserved_gte_0"),
            models.CheckConstraint(
                condition=Q(physical_qty__gte=F("reserved_qty")), name="physical_gte_reserved"
            ),
        ]

    @property
    def available_qty(self):
        return self.physical_qty - self.reserved_qty


class StockMovement(ImmutableModel):
    class Reason(models.TextChoices):
        RECEIPT = "RECEIPT"
        ORDER_RESERVED = "ORDER_RESERVED"
        ORDER_RELEASED = "ORDER_RELEASED"
        ORDER_SHIPPED = "ORDER_SHIPPED"
        RETURN_RESTOCK = "RETURN_RESTOCK"
        STORE_SALE = "STORE_SALE"
        ADJUSTMENT = "ADJUSTMENT"
        IMPORT = "IMPORT"
        INITIAL = "INITIAL"

    offer = models.ForeignKey("catalog.SellerOffer", on_delete=models.PROTECT, related_name="movements")
    physical_delta = models.IntegerField()
    reserved_delta = models.IntegerField()
    physical_after = models.IntegerField()
    reserved_after = models.IntegerField()
    reason = models.CharField(max_length=20, choices=Reason.choices)
    comment = models.CharField(max_length=240, blank=True)
    reference_type = models.CharField(max_length=30, blank=True)
    reference_id = models.CharField(max_length=64, blank=True)
    event_key = models.CharField(max_length=120, unique=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["offer", "created_at"])]
        ordering = ["-created_at", "-id"]
