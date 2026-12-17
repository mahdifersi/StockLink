import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q


class Category(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    name_fr = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80, blank=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    position = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name_fr"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name_fr


class Brand(models.Model):
    name = models.CharField(max_length=80, unique=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    """Shared reference for one precise variant (e.g. sunflower oil 1 L bottle)."""

    class Status(models.TextChoices):
        PENDING = "PENDING"
        APPROVED = "APPROVED"
        REJECTED = "REJECTED"
        MERGED = "MERGED"

    class NetUnit(models.TextChoices):
        L = "L"
        ML = "ML"
        KG = "KG"
        G = "G"
        UNIT = "UNIT"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, null=True, blank=True, related_name="products")
    name_fr = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)
    variant = models.CharField(max_length=80, blank=True)
    net_content = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    net_unit = models.CharField(max_length=4, choices=NetUnit.choices, blank=True)
    gtin = models.CharField(max_length=14, blank=True, db_index=True)
    photo = models.ImageField(upload_to="products/", blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    merged_into = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="merged_from"
    )
    submitted_by = models.ForeignKey(
        "organizations.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "category"]),
            GinIndex(name="product_name_fr_trgm", fields=["name_fr"], opclasses=["gin_trgm_ops"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["gtin"], condition=Q(status="APPROVED") & ~Q(gtin=""), name="uniq_approved_gtin"
            )
        ]

    def __str__(self):
        return self.name_fr


class SellerOffer(models.Model):
    class SaleUnit(models.TextChoices):
        UNIT = "UNIT"
        PACK = "PACK"
        CARTON = "CARTON"
        BAG = "BAG"
        CRATE = "CRATE"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="offers")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="offers")
    sku = models.CharField(max_length=64)
    sale_unit = models.CharField(max_length=8, choices=SaleUnit.choices, default=SaleUnit.CARTON)
    pieces_per_unit = models.PositiveIntegerField(default=1)
    min_qty = models.PositiveIntegerField(default=1)
    step_qty = models.PositiveIntegerField(default=1)
    base_price_millimes = models.BigIntegerField()
    low_stock_threshold = models.PositiveIntegerField(default=0)
    lead_time_days = models.PositiveSmallIntegerField(default=1)
    is_published = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["seller", "sku"], name="uniq_seller_sku"),
            models.CheckConstraint(condition=Q(base_price_millimes__gt=0), name="offer_price_gt_0"),
            models.CheckConstraint(
                condition=Q(min_qty__gte=1) & Q(step_qty__gte=1) & Q(pieces_per_unit__gte=1),
                name="offer_qty_rules",
            ),
        ]
        indexes = [
            models.Index(fields=["seller", "is_published"]),
            models.Index(fields=["product", "is_published"]),
            GinIndex(name="offer_sku_trgm", fields=["sku"], opclasses=["gin_trgm_ops"]),
        ]

    @property
    def is_active(self):
        return self.is_published and self.archived_at is None


class PriceTier(models.Model):
    offer = models.ForeignKey(SellerOffer, on_delete=models.CASCADE, related_name="tiers")
    min_qty = models.PositiveIntegerField()
    unit_price_millimes = models.BigIntegerField()

    class Meta:
        ordering = ["min_qty"]
        constraints = [
            models.UniqueConstraint(fields=["offer", "min_qty"], name="uniq_tier_min_qty"),
            models.CheckConstraint(condition=Q(unit_price_millimes__gt=0), name="tier_price_gt_0"),
        ]


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favorites")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+")
    offer = models.ForeignKey(SellerOffer, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "organization", "offer"], name="uniq_favorite")
        ]


class FollowedSeller(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+")
    seller = models.ForeignKey(
        "organizations.Organization", on_delete=models.CASCADE, related_name="followers"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "organization", "seller"], name="uniq_follow")]


class ImportBatch(models.Model):
    class Status(models.TextChoices):
        PREVIEW = "PREVIEW"
        APPLIED = "APPLIED"
        CONFLICT = "CONFLICT"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seller = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="imports")
    client_import_id = models.CharField(max_length=64)
    file_name = models.CharField(max_length=200)
    file_sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PREVIEW)
    rows = models.JSONField(default=list)  # normalised valid rows with observed versions
    errors = models.JSONField(default=list)
    summary = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["seller", "client_import_id"], name="uniq_import_id")]
