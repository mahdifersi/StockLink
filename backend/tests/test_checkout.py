import pytest

from apps.checkout.models import CartLine, CheckoutGroup
from apps.inventory.models import InventoryBalance, StockMovement
from apps.orders.models import Order
from tests import factories as f
from tests.helpers import confirm, quote, run_concurrently

pytestmark = pytest.mark.django_db


def bal(offer):
    return InventoryBalance.objects.get(offer=offer)


def put(c, offer, qty):
    return c.put(f"/api/v1/cart/lines/{offer.id}", {"qty": qty}, format="json")


def group_a(s, method="DELIVERY"):
    return {"seller_id": str(s["a"].id), "method": method, "address_id": str(s["address"].id)}


def group_b(s):
    return {"seller_id": str(s["b"].id), "method": "PICKUP"}


def test_t04_reference_quantities_through_api(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    r = put(c, s["offer_a"], 4)
    g = r.data["groups"][0]
    assert g["subtotal_millimes"] == 96000 and g["missing_millimes"] == 4000 and not g["can_checkout"]
    assert "BELOW_SELLER_MINIMUM" in g["errors"]
    assert quote(c, [group_a(s)]).status_code == 409
    r = put(c, s["offer_a"], 9)
    assert r.status_code == 400 and r.data["code"] == "QTY_STEP" and r.data["details"]["next_valid_qty"] == 10
    assert CartLine.objects.get().qty == 4  # never silently corrected
    g = put(c, s["offer_a"], 10).data["groups"][0]
    line = g["lines"][0]
    assert (line["unit_price_millimes"], line["line_total_millimes"], line["pieces"]) == (22500, 225000, 120)
    assert (g["subtotal_millimes"], g["fee_millimes"], g["total_millimes"]) == (225000, 8000, 233000)
    g = put(c, s["offer_a"], 12).data["groups"][0]
    assert (g["subtotal_millimes"], g["fee_millimes"], g["total_millimes"]) == (270000, 0, 270000)


def test_t05_multi_seller_checkout(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    put(c, s["offer_b"], 3)
    q = quote(c, [group_a(s), group_b(s)])
    assert q.status_code == 201, q.data
    assert q.data["total_millimes"] == 278000
    r = confirm(c, q.data, f.key())
    assert r.status_code == 201, r.data
    totals = sorted(o["total_millimes"] for o in r.data["orders"])
    assert totals == [45000, 233000] and r.data["total_millimes"] == 278000
    assert Order.objects.count() == 2 and CartLine.objects.count() == 0
    assert bal(s["offer_a"]).reserved_qty == 10 and bal(s["offer_b"]).reserved_qty == 3
    # each seller sees only its own order
    ca = f.client_for(s["a_owner"], s["a"])
    cb = f.client_for(s["b_owner"], s["b"])
    la, lb = ca.get("/api/v1/orders").data, cb.get("/api/v1/orders").data
    assert la["count"] == 1 and la["results"][0]["total_millimes"] == 233000
    assert lb["count"] == 1 and lb["results"][0]["total_millimes"] == 45000
    other_order = lb["results"][0]["id"]
    assert ca.get(f"/api/v1/orders/{other_order}").status_code == 404
    # buyer sees both
    assert c.get("/api/v1/orders").data["count"] == 2


def test_only_selected_groups_are_validated(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    put(c, s["offer_b"], 3)
    q = quote(c, [group_b(s)]).data
    assert q["total_millimes"] == 45000
    assert confirm(c, q, f.key()).status_code == 201
    remaining = CartLine.objects.get()
    assert remaining.offer_id == s["offer_a"].id and remaining.qty == 10


def test_t06_insufficient_stock_rolls_back_everything(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    put(c, s["offer_b"], 3)
    q = quote(c, [group_a(s), group_b(s)]).data
    # Store sale empties B between quote and confirmation
    from apps.inventory.services import manual_adjustment

    manual_adjustment(offer=s["offer_b"], actor=s["b_owner"], physical_delta=-49, reason="STORE_SALE", comment="vente comptoir",
                      expected_version=bal(s["offer_b"]).version, client_key="k1")
    r = confirm(c, q, f.key())
    assert r.status_code == 409 and r.data["code"] == "INSUFFICIENT_STOCK"
    assert r.data["details"] == {**r.data["details"], "sku": "EAU-6", "requested": 3, "available": 1}
    assert Order.objects.count() == 0 and CheckoutGroup.objects.count() == 0
    assert bal(s["offer_a"]).reserved_qty == 0 and bal(s["offer_b"]).reserved_qty == 0
    assert CartLine.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_t07_two_buyers_last_lots():
    s = f.reference_scenario()
    o = f.offer(s["a"], f.product("Sucre 1 kg", category="sucre-cafe-the"), sku="SUCRE-10", pieces=10, min_qty=1, step=1,
                price=20000, stock=10)
    shop2, u2, addr2 = f.buyer("Épicerie 2")
    c1 = f.client_for(s["buyer_user"], s["buyer"])
    c2 = f.client_for(u2, shop2)
    put(c1, o, 8)
    put(c2, o, 8)
    q1 = quote(c1, [group_a(s)]).data
    q2 = quote(c2, [{"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(addr2.id)}]).data
    r1, r2 = run_concurrently(lambda: confirm(c1, q1, f.key()), lambda: confirm(c2, q2, f.key()))
    codes = sorted([r1.status_code, r2.status_code])
    assert codes == [201, 409], (r1.data, r2.data)
    loser = r1 if r1.status_code == 409 else r2
    assert loser.data["code"] == "INSUFFICIENT_STOCK" and loser.data["details"]["available"] == 2
    assert "Épicerie" not in loser.data["message"]  # no other buyer exposed
    b = bal(o)
    assert (b.physical_qty, b.reserved_qty, b.available_qty) == (10, 8, 2)


@pytest.mark.django_db(transaction=True)
def test_t08_double_click_and_lost_response():
    s = f.reference_scenario()
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    key = f.key()
    r1, r2 = run_concurrently(lambda: confirm(c, q, key), lambda: confirm(c, q, key))
    assert {r1.status_code, r2.status_code} <= {200, 201}
    refs1 = [o["reference"] for o in r1.data["orders"]]
    assert refs1 == [o["reference"] for o in r2.data["orders"]]
    # lost response: replay later, cart now empty → same result
    r3 = confirm(c, q, key)
    assert r3.status_code == 200 and r3.data["replayed"] and [o["reference"] for o in r3.data["orders"]] == refs1
    assert Order.objects.count() == 1
    assert bal(s["offer_a"]).reserved_qty == 10
    assert StockMovement.objects.filter(reason="ORDER_RESERVED").count() == 1


def test_t09_same_key_other_quote(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q1 = quote(c, [group_a(s)]).data
    key = f.key()
    assert confirm(c, q1, key).status_code == 201
    put(c, s["offer_b"], 3)
    q2 = quote(c, [group_b(s)]).data
    r = confirm(c, q2, key)
    assert r.status_code == 409 and r.data["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert Order.objects.count() == 1 and bal(s["offer_b"]).reserved_qty == 0
    assert CartLine.objects.filter(offer=s["offer_b"]).exists()


def test_t12_price_increase_after_quote(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    seller = f.client_for(s["a_owner"], s["a"])
    offer = seller.get(f"/api/v1/seller/offers/{s['offer_a'].id}").data
    r = seller.patch(f"/api/v1/seller/offers/{s['offer_a'].id}",
                     {"version": offer["version"], "base_price_millimes": 25000, "tiers": [{"min_qty": 10, "unit_price_millimes": 23000}]},
                     format="json")
    assert r.status_code == 200, r.data
    r = confirm(c, q, f.key())
    assert r.status_code == 409 and r.data["code"] == "QUOTE_CHANGED"
    assert r.data["details"]["previous_total_millimes"] == 233000
    assert r.data["details"]["new_total_millimes"] == 238000 and r.data["details"]["difference_millimes"] == 5000
    assert Order.objects.count() == 0
    # cart shows the change; a new quote is needed
    line = c.get("/api/v1/cart").data["groups"][0]["lines"][0]
    assert line["price_changed"] and line["seen_unit_price_millimes"] == 22500 and line["unit_price_millimes"] == 23000
    q2 = quote(c, [group_a(s)]).data
    assert q2["total_millimes"] == 238000
    assert confirm(c, q, f.key()).data["code"] == "QUOTE_SUPERSEDED"
    r = confirm(c, q2, f.key())
    assert r.status_code == 201
    from apps.orders.models import OrderItem

    item = OrderItem.objects.get()
    assert item.unit_price_millimes == 23000
    # history unchanged by a later price change
    offer = seller.get(f"/api/v1/seller/offers/{s['offer_a'].id}").data
    seller.patch(f"/api/v1/seller/offers/{s['offer_a'].id}", {"version": offer["version"], "base_price_millimes": 30000,
                                                              "tiers": []}, format="json")
    item.refresh_from_db()
    assert item.unit_price_millimes == 23000 and item.line_total_millimes == 230000


def test_t14_out_of_zone_with_pickup(scenario):
    s = scenario
    s["a"].pickup_enabled = True
    s["a"].pickup_address = "Dépôt A"
    s["a"].min_order_millimes = 50000
    s["a"].save()
    from apps.organizations.models import Address

    tunis = Address.objects.create(organization=s["buyer"], label="Tunis", recipient_name="X", phone="+21698000001",
                                   governorate="TUNIS", city="Tunis", line="Rue Y")
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 4)
    g = c.get(f"/api/v1/cart?address_id={tunis.id}").data["groups"][0]
    assert g["options"]["DELIVERY"] == {"available": False, "error": "OUT_OF_ZONE"}
    assert g["options"]["PICKUP"]["available"] and g["options"]["PICKUP"]["fee_millimes"] == 0
    r = quote(c, [{"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(tunis.id)}])
    assert r.status_code == 409 and "OUT_OF_ZONE" in r.data["details"]["groups"][0]["errors"]
    r = quote(c, [{"seller_id": str(s["a"].id), "method": "PICKUP"}])
    assert r.status_code == 201
    assert r.data["groups"][0]["fee_millimes"] == 0 and r.data["total_millimes"] == 96000


def test_city_rule_overrides_governorate(scenario):
    s = scenario
    f.zone(s["a"], "SFAX", city="Sakiet Ezzit", min_order=0, fee=3000)
    from apps.organizations.models import Address

    sakiet = Address.objects.create(organization=s["buyer"], label="Sakiet", recipient_name="X", phone="+21698000001",
                                    governorate="SFAX", city="  sakiet  EZZIT", line="Rue Y")
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 2)
    g = c.get(f"/api/v1/cart?address_id={sakiet.id}").data["groups"][0]
    assert g["fee_millimes"] == 3000 and g["can_checkout"]


def test_duplicate_zone_rule_rejected(scenario):
    s = scenario
    c = f.client_for(s["a_owner"], s["a"])
    r = c.post("/api/v1/seller/delivery-rules", {"governorate": "SFAX", "city": "", "min_order_millimes": 0, "fee_millimes": 1000},
               format="json")
    assert r.status_code == 409 and r.data["code"] == "RULE_CONFLICT"


@pytest.mark.django_db(transaction=True)
def test_t25_same_quote_two_keys():
    s = f.reference_scenario()
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    r1, r2 = run_concurrently(lambda: confirm(c, q, f.key()), lambda: confirm(c, q, f.key()))
    codes = sorted([r1.status_code, r2.status_code])
    assert codes == [201, 409]
    loser = r1 if r1.status_code == 409 else r2
    assert loser.data["code"] == "QUOTE_ALREADY_CONFIRMED"
    assert Order.objects.count() == 1 and bal(s["offer_a"]).reserved_qty == 10


def test_t27_session_expired_then_check_result(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    key = f.key()
    # Before any attempt: lookup says nothing happened
    assert c.get(f"/api/v1/checkout/confirmations/{key}").status_code == 404
    assert confirm(c, q, key).status_code == 201  # response "lost" by the client
    c.logout()
    r = confirm(c, q, key)
    assert r.status_code == 401 and r.data["code"] == "NOT_AUTHENTICATED"
    c2 = f.client_for(s["buyer_user"], s["buyer"])  # re-login
    r = c2.get(f"/api/v1/checkout/confirmations/{key}")
    assert r.status_code == 200 and len(r.data["orders"]) == 1
    assert Order.objects.count() == 1


def test_quote_expired(scenario):
    from datetime import timedelta

    from django.utils import timezone

    from apps.checkout.models import CheckoutQuote

    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    CheckoutQuote.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    r = confirm(c, q, f.key())
    assert r.status_code == 409 and r.data["code"] == "QUOTE_EXPIRED"


def test_missing_idempotency_key(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    put(c, s["offer_a"], 10)
    q = quote(c, [group_a(s)]).data
    r = c.post("/api/v1/checkout/confirm", {"quote_id": q["quote_id"], "cart_version": q["cart_version"]}, format="json")
    assert r.status_code == 400 and r.data["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_add_more_than_available_suggests_last_valid(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    r = put(c, s["offer_a"], 102)
    assert r.status_code == 409 and r.data["code"] == "INSUFFICIENT_STOCK"
    assert r.data["details"]["available"] == 100 and r.data["details"]["suggested_qty"] == 100


def test_seller_cannot_buy_and_unapproved_cannot_quote(scenario):
    s = scenario
    assert f.client_for(s["a_owner"], s["a"]).get("/api/v1/cart").status_code == 403
    s["buyer"].status = "SUSPENDED"
    s["buyer"].save()
    c = f.client_for(s["buyer_user"], s["buyer"])
    assert put(c, s["offer_a"], 10).status_code == 403
