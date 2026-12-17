"""Wholesaler promo codes: management rights, discount computation, checkout integration, usage limits."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.checkout.models import CartLine
from apps.inventory.models import InventoryBalance
from apps.orders.models import Order
from apps.pricing.engine import promo_discount
from apps.pricing.models import PromoCode, PromoRedemption
from tests import factories as f
from tests.helpers import confirm, quote, run_concurrently

pytestmark = pytest.mark.django_db


def put(c, offer, qty):
    return c.put(f"/api/v1/cart/lines/{offer.id}", {"qty": qty}, format="json")


def group_a(s, code=None, address=None):
    g = {"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str((address or s["address"]).id)}
    if code is not None:
        g["promo_code"] = code
    return g


def make_code(s, code="BIENVENUE10", **kw):
    c = f.client_for(s["a_owner"], s["a"])
    body = {"code": code, "kind": "PERCENT", "percent_bp": 1000} | kw
    r = c.post("/api/v1/seller/promo-codes", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


# --- Computation --------------------------------------------------------------------------------


def test_discount_computation_in_millimes():
    assert promo_discount("PERCENT", 225000, percent_bp=1000) == 22500  # 10 %
    assert promo_discount("PERCENT", 1001, percent_bp=1250) == 125  # 125.125 → 125
    assert promo_discount("PERCENT", 1000, percent_bp=5) == 1  # 0.5 → 1 (half up)
    assert promo_discount("AMOUNT", 30000, amount_millimes=5000) == 5000
    assert promo_discount("AMOUNT", 3000, amount_millimes=5000) == 3000  # never above the goods
    assert promo_discount("PERCENT", 0, percent_bp=1000) == 0


# --- Management ---------------------------------------------------------------------------------


def test_only_the_wholesaler_owner_manages_codes(scenario):
    s = scenario
    created = make_code(s, "bienvenue10 ")
    assert created["code"] == "BIENVENUE10" and created["uses"] == 0
    owner = f.client_for(s["a_owner"], s["a"])
    sales = f.user()
    f.member(sales, s["a"], "SALES")
    assert f.client_for(sales, s["a"]).get("/api/v1/seller/promo-codes").status_code == 403
    assert (
        f.client_for(sales, s["a"])
        .post("/api/v1/seller/promo-codes", {"code": "X10", "kind": "PERCENT", "percent_bp": 1000}, format="json")
        .status_code
        == 403
    )
    # Retailers cannot reach the management API; another wholesaler cannot see A's codes.
    assert f.client_for(s["buyer_user"], s["buyer"]).get("/api/v1/seller/promo-codes").status_code == 403
    other = f.client_for(s["b_owner"], s["b"])
    assert other.get(f"/api/v1/seller/promo-codes/{created['id']}").status_code == 404
    assert other.get("/api/v1/seller/promo-codes").data["count"] == 0
    # Validation
    dup = owner.post("/api/v1/seller/promo-codes", {"code": "BIENVENUE10", "kind": "PERCENT", "percent_bp": 500}, format="json")
    assert dup.status_code == 409 and dup.data["code"] == "PROMO_CODE_TAKEN"
    bad = owner.post("/api/v1/seller/promo-codes", {"code": "a b", "kind": "PERCENT", "percent_bp": 500}, format="json")
    assert bad.status_code == 400 and bad.data["code"] == "PROMO_CODE_FORMAT"
    too_much = owner.post("/api/v1/seller/promo-codes", {"code": "MOITIE", "kind": "PERCENT", "percent_bp": 9500}, format="json")
    assert too_much.status_code == 400
    no_amount = owner.post("/api/v1/seller/promo-codes", {"code": "FIXE", "kind": "AMOUNT"}, format="json")
    assert no_amount.status_code == 400
    # Versioned update
    r = owner.patch(f"/api/v1/seller/promo-codes/{created['id']}", {"is_active": False, "expected_version": 1}, format="json")
    assert r.status_code == 200 and r.data["is_active"] is False and r.data["version"] == 2
    stale = owner.patch(f"/api/v1/seller/promo-codes/{created['id']}", {"is_active": True, "expected_version": 1}, format="json")
    assert stale.status_code == 409 and stale.data["code"] == "VERSION_CONFLICT"


# --- Checkout -------------------------------------------------------------------------------------


def test_code_discounts_goods_only_and_is_frozen_on_the_order(scenario):
    s = scenario
    make_code(s, "BIENVENUE10")
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)  # 225,000 goods + 8,000 delivery
    put(c, s["offer_b"], 3)  # 45,000, pickup, no code
    preview = c.post("/api/v1/checkout/promo-preview", {"seller_id": str(s["a"].id), "code": "bienvenue10"}, format="json")
    assert preview.status_code == 200 and preview.data["discount_millimes"] == 22500 and preview.data["error"] is None
    q = quote(c, [group_a(s, "bienvenue10"), {"seller_id": str(s["b"].id), "method": "PICKUP"}])
    assert q.status_code == 201, q.data
    ga = next(g for g in q.data["groups"] if g["seller_id"] == str(s["a"].id))
    assert (ga["subtotal_millimes"], ga["discount_millimes"], ga["fee_millimes"], ga["total_millimes"]) == (
        225000,
        22500,
        8000,
        210500,
    )
    assert q.data["total_millimes"] == 210500 + 45000
    r = confirm(c, q.data, f.key())
    assert r.status_code == 201, r.data
    oa = Order.objects.get(seller=s["a"])
    assert (oa.promo_code, oa.discount_millimes, oa.total_millimes) == ("BIENVENUE10", 22500, 210500)
    assert Order.objects.get(seller=s["b"]).discount_millimes == 0
    red = PromoRedemption.objects.get()
    assert red.order == oa and red.discount_millimes == 22500
    # Shown to both parties and on the purchase order PDF.
    seller = f.client_for(s["a_owner"], s["a"])
    detail = seller.get(f"/api/v1/orders/{oa.id}").data
    assert detail["discount_millimes"] == 22500 and detail["promo_code"] == "BIENVENUE10"
    pdf = c.get(f"/api/v1/orders/{oa.id}/documents/purchase_order")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
    stats = seller.get("/api/v1/seller/promo-codes").data["results"][0]
    assert stats["uses"] == 1 and stats["discount_total_millimes"] == 22500


def test_free_delivery_threshold_applies_after_discount(scenario):
    s = scenario
    make_code(s, "GROS", kind="AMOUNT", percent_bp=None, amount_millimes=30000)
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 12)  # 270,000 of goods; free delivery from 250,000
    no_code = quote(c, [group_a(s)]).data["groups"][0]
    assert (no_code["fee_millimes"], no_code["total_millimes"]) == (0, 270000)
    g = quote(c, [group_a(s, "GROS")]).data["groups"][0]
    # 270,000 - 30,000 = 240,000 < 250,000: delivery is charged again.
    assert (g["discount_millimes"], g["fee_millimes"], g["total_millimes"]) == (30000, 8000, 248000)
    cart = c.get("/api/v1/cart").data["groups"][0]["options"]["DELIVERY"]
    assert cart["base_fee_millimes"] == 8000 and cart["free_threshold_millimes"] == 250000


def test_seller_minimum_applies_after_discount(scenario):
    s = scenario
    make_code(s, "MOINS50", kind="AMOUNT", percent_bp=None, amount_millimes=50000)
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 6)  # 144,000 of goods, wholesaler minimum 100,000
    assert quote(c, [group_a(s)]).status_code == 201
    r = quote(c, [group_a(s, "MOINS50")])  # 94,000 after discount
    assert r.status_code == 409 and r.data["code"] == "CHECKOUT_BLOCKED"
    grp = r.data["details"]["groups"][0]
    assert "BELOW_SELLER_MINIMUM" in grp["errors"] and grp["missing_millimes"] == 6000


@pytest.mark.parametrize(
    "setup,expected",
    [
        (dict(is_active=False), "PROMO_UNKNOWN"),
        (dict(ends_at=timezone.now() - timedelta(days=1), starts_at=timezone.now() - timedelta(days=9)), "PROMO_EXPIRED"),
        (dict(starts_at=timezone.now() + timedelta(days=1)), "PROMO_NOT_STARTED"),
        (dict(min_subtotal_millimes=300000), "PROMO_MIN_SUBTOTAL"),
    ],
)
def test_unusable_codes_block_the_group_without_effect(scenario, setup, expected):
    s = scenario
    PromoCode.objects.create(seller=s["a"], code="ETE", kind="PERCENT", percent_bp=500, created_by=s["a_owner"], **setup)
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    r = quote(c, [group_a(s, "ete")])
    assert r.status_code == 409 and r.data["code"] == "CHECKOUT_BLOCKED"
    assert expected in r.data["details"]["groups"][0]["errors"]
    if expected == "PROMO_MIN_SUBTOTAL":
        assert r.data["details"]["groups"][0]["promo"]["details"]["missing_millimes"] == 75000


def test_code_of_another_wholesaler_is_unknown(scenario):
    s = scenario
    PromoCode.objects.create(seller=s["b"], code="EAU5", kind="PERCENT", percent_bp=500, created_by=s["b_owner"])
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    r = quote(c, [group_a(s, "EAU5")])
    assert r.status_code == 409 and "PROMO_UNKNOWN" in r.data["details"]["groups"][0]["errors"]


def test_code_disabled_or_changed_after_quote(scenario):
    s = scenario
    promo = make_code(s, "FLASH")
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s, "FLASH")]).data
    PromoCode.objects.filter(pk=promo["id"]).update(percent_bp=500)  # wholesaler lowers the discount
    r = confirm(c, q, f.key())
    assert r.status_code == 409 and r.data["code"] == "QUOTE_CHANGED"
    assert r.data["details"]["difference_millimes"] == 11250  # 22,500 → 11,250
    q2 = quote(c, [group_a(s, "FLASH")]).data
    PromoCode.objects.filter(pk=promo["id"]).update(is_active=False)
    r2 = confirm(c, q2, f.key())
    assert r2.status_code == 409 and r2.data["code"] == "CHECKOUT_BLOCKED"
    assert Order.objects.count() == 0 and CartLine.objects.count() == 1
    assert InventoryBalance.objects.get(offer=s["offer_a"]).reserved_qty == 0


def test_per_buyer_limit_and_release_on_cancellation(scenario):
    s = scenario
    make_code(s, "UNEFOIS", max_uses_per_buyer=1)
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s, "UNEFOIS")]).data
    assert confirm(c, q, f.key()).status_code == 201
    put(c, s["offer_a"], 10)
    again = quote(c, [group_a(s, "UNEFOIS")])
    assert again.status_code == 409 and "PROMO_ALREADY_USED" in again.data["details"]["groups"][0]["errors"]
    order = Order.objects.get()
    cancel = c.post(f"/api/v1/orders/{order.id}/transitions", {"action": "cancel", "version": order.version}, format="json")
    assert cancel.status_code == 200, cancel.data
    assert quote(c, [group_a(s, "UNEFOIS")]).status_code == 201  # use released by the cancellation


@pytest.mark.django_db(transaction=True)
def test_last_use_cannot_be_taken_twice_concurrently():
    s = f.reference_scenario()
    PromoCode.objects.create(seller=s["a"], code="DERNIER", kind="AMOUNT", amount_millimes=10000, max_uses=1, created_by=s["a_owner"])
    shop2, u2, addr2 = f.buyer("Épicerie 2")
    c1 = f.client_for(s["buyer_user"], s["buyer"])
    c2 = f.client_for(u2, shop2)
    put(c1, s["offer_a"], 10)
    put(c2, s["offer_a"], 10)
    q1 = quote(c1, [group_a(s, "DERNIER")]).data
    q2 = quote(c2, [group_a(s, "DERNIER", address=addr2)]).data
    r1, r2 = run_concurrently(lambda: confirm(c1, q1, f.key()), lambda: confirm(c2, q2, f.key()))
    assert sorted([r1.status_code, r2.status_code]) == [201, 409], (r1.data, r2.data)
    loser = r1 if r1.status_code == 409 else r2
    assert loser.data["code"] == "CHECKOUT_BLOCKED"
    assert "PROMO_EXHAUSTED" in loser.data["details"]["groups"][0]["errors"]
    assert PromoRedemption.objects.count() == 1 and Order.objects.count() == 1
    assert InventoryBalance.objects.get(offer=s["offer_a"]).reserved_qty == 10  # loser reserved nothing
