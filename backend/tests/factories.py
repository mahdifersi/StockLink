"""Test fixtures builders (isolated from the demo seed)."""

import itertools
import uuid
from datetime import timedelta

from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, PriceTier, Product, SellerOffer
from apps.common.context import SESSION_KEY
from apps.inventory.models import InventoryBalance, StockMovement
from apps.organizations.models import Address, DeliveryRule, Membership, Organization
from apps.subscriptions.models import Plan, Subscription

_seq = itertools.count(1)
PASSWORD = "Str0ng-pass-for-tests"


def ensure_reference():
    """Plans and categories come from data migrations; transactional tests truncate them, so re-create idempotently."""
    import importlib

    from django.apps import apps as django_apps

    if Plan.objects.exists() and Category.objects.exists():
        return
    importlib.import_module("apps.subscriptions.migrations.0002_default_plans").forward(django_apps, None)
    importlib.import_module("apps.catalog.migrations.0002_default_categories").forward(django_apps, None)


def user(email=None, **kw):
    email = email or f"user{next(_seq)}@example.test"
    kw.setdefault("email_verified_at", timezone.now())
    return User.objects.create_user(email=email, password=PASSWORD, first_name="Test", last_name="User", **kw)


def org(kind, status="APPROVED", name=None, **kw):
    n = next(_seq)
    defaults = dict(
        legal_name=name or f"Org {n}", display_name=name or f"Org {n}", phone="+21698000000", governorate="SFAX",
        city="Sfax", address_line="Rue 1", business_id=f"BID{n:05d}", approved_at=timezone.now() if status == "APPROVED" else None,
    )
    defaults.update(kw)
    return Organization.objects.create(kind=kind, status=status, **defaults)


def member(u, o, role="OWNER"):
    return Membership.objects.create(user=u, organization=o, role=role)


def subscribe(o, plan_code="pro", days=30, start=None):
    ensure_reference()
    plan = Plan.objects.get(code=plan_code)
    start = start or timezone.now() - timedelta(days=1)
    return Subscription.objects.create(organization=o, plan=plan, starts_at=start, ends_at=start + timedelta(days=days))


def seller(name=None, pickup=False, min_order=0, plan="pro", **kw):
    o = org("WHOLESALER", name=name, pickup_enabled=pickup, pickup_address="Zone industrielle, Sfax" if pickup else "",
            min_order_millimes=min_order, **kw)
    u = user()
    member(u, o, "OWNER")
    if plan:
        subscribe(o, plan)
    return o, u


def buyer(name=None, governorate="SFAX", city="Sfax", **kw):
    o = org("RETAILER", name=name, governorate=governorate, city=city, **kw)
    u = user()
    member(u, o, "OWNER")
    addr = Address.objects.create(organization=o, label="Boutique", recipient_name="Épicerie", phone="+21698111222",
                                  governorate=governorate, city=city, line="Avenue Habib Bourguiba", is_default=True)
    return o, u, addr


def zone(s, governorate="SFAX", city="", min_order=0, fee=0, free=None, lead=1):
    return DeliveryRule.objects.create(seller=s, governorate=governorate, city=city, min_order_millimes=min_order,
                                       fee_millimes=fee, free_threshold_millimes=free, lead_time_days=lead)


def product(name="Huile de tournesol 1 L", category="huiles", gtin="", status="APPROVED", **kw):
    ensure_reference()
    return Product.objects.create(category=Category.objects.get(code=category), name_fr=name, gtin=gtin, status=status,
                                  variant=kw.pop("variant", "Bouteille 1 L"), **kw)


def offer(s, p=None, sku=None, pieces=12, min_qty=1, step=1, price=24000, tiers=(), stock=100, published=True, sale_unit="CARTON", **kw):
    p = p or product()
    o = SellerOffer.objects.create(seller=s, product=p, sku=sku or f"SKU-{next(_seq)}", pieces_per_unit=pieces, min_qty=min_qty,
                                   step_qty=step, base_price_millimes=price, is_published=published, sale_unit=sale_unit, **kw)
    for q, pr in tiers:
        PriceTier.objects.create(offer=o, min_qty=q, unit_price_millimes=pr)
    InventoryBalance.objects.create(offer=o, physical_qty=0)
    if stock:
        from django.db import transaction

        from apps.inventory.services import apply_movement, lock_balances

        with transaction.atomic():
            b = lock_balances([o.id])[str(o.id)]
            apply_movement(b, physical_delta=stock, reserved_delta=0, reason=StockMovement.Reason.INITIAL,
                           event_key=f"test-initial:{o.id}")
    return o


def client_for(u, o=None, csrf=False):
    c = APIClient(enforce_csrf_checks=csrf)
    c.force_login(u)
    if o is not None:
        s = c.session
        s[SESSION_KEY] = str(o.id)
        s.save()
        c.defaults["HTTP_X_ORGANIZATION_ID"] = str(o.id)
    return c


def admin_user():
    u = User.objects.create_superuser(email=f"admin{next(_seq)}@example.test", password=PASSWORD)
    return u


def key():
    return uuid.uuid4().hex


def reference_scenario():
    """Section 06 contract: sellers A and B, buyer in Sfax."""
    a, a_owner = seller("Grossiste A")
    zone(a, "SFAX", min_order=100000, fee=8000, free=250000)
    oil = product("Huile de tournesol 1 L", gtin="06194000000017")
    offer_a = offer(a, oil, sku="HUILE-12", pieces=12, min_qty=2, step=2, price=24000, tiers=[(10, 22500)], stock=100)
    b, b_owner = seller("Grossiste B", pickup=True, min_order=30000)
    water = product("Eau minérale 1,5 L", category="eaux", variant="Pack 6 x 1,5 L")
    offer_b = offer(b, water, sku="EAU-6", pieces=6, min_qty=1, step=1, price=15000, stock=50, sale_unit="PACK")
    shop, shop_owner, addr = buyer("Épicerie Sfax")
    return {"a": a, "a_owner": a_owner, "offer_a": offer_a, "b": b, "b_owner": b_owner, "offer_b": offer_b,
            "buyer": shop, "buyer_user": shop_owner, "address": addr, "oil": oil}
