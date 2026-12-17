from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.inventory.models import InventoryBalance, StockMovement
from apps.orders import services
from apps.orders.models import Order, OrderEvent, PaymentEvent
from tests import factories as f
from tests.helpers import confirm, quote, run_concurrently

pytestmark = pytest.mark.django_db


def place(s, qty_a=10, qty_b=0):
    c = f.client_for(s["buyer_user"], s["buyer"])
    groups = []
    if qty_a:
        c.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": qty_a}, format="json")
        groups.append({"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(s["address"].id)})
    if qty_b:
        c.put(f"/api/v1/cart/lines/{s['offer_b'].id}", {"qty": qty_b}, format="json")
        groups.append({"seller_id": str(s["b"].id), "method": "PICKUP"})
    q = quote(c, groups).data
    r = confirm(c, q, f.key())
    assert r.status_code == 201, r.data
    return c, r.data["orders"]


def act(c, order_id, action, **extra):
    v = c.get(f"/api/v1/orders/{order_id}").data["version"]
    return c.post(f"/api/v1/orders/{order_id}/transitions", {"action": action, "version": v, **extra}, format="json")


def bal(offer):
    return InventoryBalance.objects.get(offer=offer)


def test_full_delivery_flow_with_actions_by_state(scenario):
    s = scenario
    buyer, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    detail = seller.get(f"/api/v1/orders/{oid}").data
    assert {a["action"] for a in detail["next_actions"]} == {"accept", "reject"}
    assert {a["action"] for a in buyer.get(f"/api/v1/orders/{oid}").data["next_actions"]} == {"cancel"}
    assert act(seller, oid, "accept").status_code == 200
    assert act(seller, oid, "prepare").status_code == 200
    assert act(seller, oid, "ready_for_pickup").status_code == 409  # delivery order
    assert act(seller, oid, "ship").status_code == 200
    b = bal(s["offer_a"])
    assert (b.physical_qty, b.reserved_qty) == (90, 0)
    r = act(seller, oid, "deliver", delivered_on=timezone.localdate().isoformat())
    assert r.status_code == 200 and r.data["status"] == "DELIVERED"
    assert act(buyer, oid, "complete").status_code == 200
    events = list(OrderEvent.objects.filter(order_id=oid).values_list("from_status", "to_status"))
    assert events == [("", "SUBMITTED"), ("SUBMITTED", "ACCEPTED"), ("ACCEPTED", "PREPARING"), ("PREPARING", "SHIPPED"),
                      ("SHIPPED", "DELIVERED"), ("DELIVERED", "COMPLETED")]
    # Logistics closure does not change payment status
    assert Order.objects.get(pk=oid).payment_status == "UNPAID"


def test_pickup_flow_stock_out_at_collection(scenario):
    s = scenario
    buyer, orders = place(s, qty_a=0, qty_b=3)
    oid = orders[0]["id"]
    seller = f.client_for(s["b_owner"], s["b"])
    for a in ("accept", "prepare", "ready_for_pickup"):
        assert act(seller, oid, a).status_code == 200
    assert bal(s["offer_b"]).physical_qty == 50
    assert act(seller, oid, "collect").status_code == 200
    b = bal(s["offer_b"])
    assert (b.physical_qty, b.reserved_qty) == (47, 0)


def test_stale_version_and_out_of_sequence_refused(scenario):
    s = scenario
    _, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    r = seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "accept", "version": 99}, format="json")
    assert r.status_code == 409 and r.data["code"] == "VERSION_CONFLICT"
    r = act(seller, oid, "ship")
    assert r.status_code == 409 and r.data["code"] == "INVALID_TRANSITION"
    r = act(seller, oid, "reject")
    assert r.status_code == 400 and r.data["code"] == "REASON_REQUIRED"
    assert act(seller, oid, "reject", reason="Rupture fournisseur").status_code == 200
    assert bal(s["offer_a"]).reserved_qty == 0


def test_no_generic_status_route(scenario):
    s = scenario
    _, orders = place(s)
    seller = f.client_for(s["a_owner"], s["a"])
    r = seller.patch(f"/api/v1/orders/{orders[0]['id']}", {"status": "DELIVERED"}, format="json")
    assert r.status_code == 405
    assert Order.objects.get().status == "SUBMITTED"


def test_t02_sales_cannot_change_price_or_payment(scenario):
    s = scenario
    _, orders = place(s)
    sales = f.user()
    f.member(sales, s["a"], "SALES")
    c = f.client_for(sales, s["a"])
    offer = c.get(f"/api/v1/seller/offers/{s['offer_a'].id}").data
    r = c.patch(f"/api/v1/seller/offers/{s['offer_a'].id}", {"version": offer["version"], "base_price_millimes": 1000}, format="json")
    assert r.status_code == 403
    s["offer_a"].refresh_from_db()
    assert s["offer_a"].base_price_millimes == 24000
    # sales can process the order...
    oid = orders[0]["id"]
    for a in ("accept", "prepare", "ship"):
        assert act(c, oid, a).status_code == 200
    assert act(c, oid, "deliver").status_code == 200
    # ...but cannot declare a payment
    v = c.get(f"/api/v1/orders/{oid}").data["version"]
    r = c.post(f"/api/v1/orders/{oid}/payments", {"kind": "PAYMENT", "amount_millimes": 233000, "method": "ESPECES",
                                                  "occurred_on": date.today().isoformat(), "version": v}, format="json")
    assert r.status_code == 403
    assert PaymentEvent.objects.count() == 0
    assert c.get("/api/v1/reports/orders.csv").status_code == 403


def test_warehouse_sees_no_amounts(scenario):
    s = scenario
    _, orders = place(s)
    wh = f.user()
    f.member(wh, s["a"], "WAREHOUSE")
    c = f.client_for(wh, s["a"])
    lst = c.get("/api/v1/orders").data["results"][0]
    assert "total_millimes" not in lst
    d = c.get(f"/api/v1/orders/{orders[0]['id']}").data
    assert "total_millimes" not in d and "unit_price_millimes" not in d["items"][0] and d["payments"] == []
    assert c.get(f"/api/v1/orders/{orders[0]['id']}/documents/purchase_order").status_code == 403
    r = c.get(f"/api/v1/orders/{orders[0]['id']}/documents/delivery_note")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert "base_price_millimes" not in c.get("/api/v1/seller/offers").data["results"][0]
    assert {a["action"] for a in d["next_actions"]} == set()  # cannot accept
    assert c.get("/api/v1/seller/dashboard").data.get("metrics") is None


def test_t03_cross_organization_access_returns_404(scenario):
    s = scenario
    buyer_c, orders = place(s)
    oid = orders[0]["id"]
    intruder, iu, _ = f.buyer("Intrus")
    ic = f.client_for(iu, intruder)
    for url in (f"/api/v1/orders/{oid}", f"/api/v1/orders/{oid}/messages", f"/api/v1/orders/{oid}/documents/purchase_order",
                f"/api/v1/orders/{oid}/reorder"):
        r = ic.get(url)
        assert r.status_code == 404, url
        assert "Grossiste" not in str(r.content)
    assert ic.post(f"/api/v1/orders/{oid}/messages", {"body": "x"}, format="json").status_code == 404
    assert act_raw(ic, oid, "cancel").status_code == 404
    other_seller, osu = f.seller("Autre grossiste")
    oc = f.client_for(osu, other_seller)
    assert oc.get(f"/api/v1/orders/{oid}/documents/purchase_order").status_code == 404
    assert oc.get(f"/api/v1/seller/offers/{s['offer_a'].id}").status_code == 404


def act_raw(c, oid, action):
    return c.post(f"/api/v1/orders/{oid}/transitions", {"action": action, "version": 1}, format="json")


def test_pdf_documents_with_arabic(scenario):
    s = scenario
    s["oil"].name_ar = "زيت دوار الشمس"
    s["oil"].save()
    buyer, orders = place(s)
    r = buyer.get(f"/api/v1/orders/{orders[0]['id']}/documents/purchase_order")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    from apps.orders.documents import shape

    assert shape("زيت") != "زيت"  # reshaped glyphs for PDF rendering
    many = Order.objects.get(pk=orders[0]["id"])
    from apps.orders.documents import build
    from apps.orders.models import OrderItem

    item = OrderItem.objects.get(order=many)
    for i in range(60):  # force pagination
        OrderItem.objects.create(order=many, offer=item.offer, product=item.product, sku=f"X{i}", product_name_fr="Ligne",
                                 product_name_ar="منتج", sale_unit="CARTON", pieces_per_unit=12, qty=1,
                                 unit_price_millimes=1000, line_total_millimes=1000)
    pdf = build(Order.objects.prefetch_related("items").get(pk=many.pk), "purchase_order")
    assert pdf.count(b"/Type /Page") - pdf.count(b"/Type /Pages") >= 2


def test_messages_thread_and_unread(scenario):
    s = scenario
    buyer, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    r = buyer.post(f"/api/v1/orders/{oid}/messages", {"body": "<script>alert(1)</script> Livraison mardi ?"}, format="json")
    assert r.status_code == 201
    assert seller.get(f"/api/v1/orders/{oid}").data["unread_messages"] == 1
    msgs = seller.get(f"/api/v1/orders/{oid}/messages").data
    assert msgs["results"][0]["body"].startswith("<script>")  # stored raw; escaped by the UI renderer (React)
    assert seller.get(f"/api/v1/orders/{oid}").data["unread_messages"] == 0


def test_admin_message_access_requires_incident_and_is_audited(scenario):
    s = scenario
    buyer, orders = place(s)
    oid = orders[0]["id"]
    admin = f.client_for(f.admin_user())
    assert admin.get(f"/api/v1/orders/{oid}/messages?as=admin").status_code == 404
    seller = f.client_for(s["a_owner"], s["a"])
    for a in ("accept", "prepare", "ship"):
        act(seller, oid, a)
    buyer.post(f"/api/v1/orders/{oid}/incidents", {"kind": "LATE", "description": "Toujours rien"}, format="json")
    assert admin.get(f"/api/v1/orders/{oid}/messages?as=admin").status_code == 200
    from apps.audit.models import AuditLog

    assert AuditLog.objects.filter(action="ORDER_MESSAGES_VIEWED").count() == 1


@pytest.mark.django_db(transaction=True)
def test_t10_expiry_and_acceptance_race():
    s = f.reference_scenario()
    _, orders = place(s)
    oid = orders[0]["id"]
    Order.objects.filter(pk=oid).update(accept_deadline=timezone.now() - timedelta(seconds=1))
    seller = f.client_for(s["a_owner"], s["a"])
    r_accept, n_expired = run_concurrently(
        lambda: seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "accept", "version": 1}, format="json"),
        lambda: services.expire_due_orders(),
    )
    o = Order.objects.get(pk=oid)
    assert o.status == "EXPIRED"
    assert r_accept.status_code == 409 and r_accept.data["code"] in ("ORDER_EXPIRED", "VERSION_CONFLICT", "INVALID_TRANSITION")
    assert OrderEvent.objects.filter(order=o).exclude(from_status="").count() == 1
    assert bal(s["offer_a"]).reserved_qty == 0
    assert StockMovement.objects.filter(reason="ORDER_RELEASED").count() == 1
    assert services.expire_due_orders() == 0  # idempotent rerun


@pytest.mark.django_db(transaction=True)
def test_t10_acceptance_wins_before_deadline():
    s = f.reference_scenario()
    _, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    r, n = run_concurrently(
        lambda: seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "accept", "version": 1}, format="json"),
        lambda: services.expire_due_orders(),
    )
    assert r.status_code == 200 and n == 0
    assert Order.objects.get(pk=oid).status == "ACCEPTED" and bal(s["offer_a"]).reserved_qty == 10


@pytest.mark.django_db(transaction=True)
def test_t11_repeated_shipment_single_stock_exit():
    s = f.reference_scenario()
    _, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    act(seller, oid, "accept")
    act(seller, oid, "prepare")
    v = seller.get(f"/api/v1/orders/{oid}").data["version"]
    r1, r2 = run_concurrently(
        lambda: seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "ship", "version": v}, format="json"),
        lambda: seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "ship", "version": v}, format="json"),
    )
    assert sorted([r1.status_code, r2.status_code]) == [200, 409]
    r3 = seller.post(f"/api/v1/orders/{oid}/transitions", {"action": "ship", "version": v}, format="json")
    assert r3.status_code == 409
    assert act(seller, oid, "deliver").status_code == 200
    b = bal(s["offer_a"])
    assert (b.physical_qty, b.reserved_qty) == (90, 0)
    assert StockMovement.objects.filter(reason="ORDER_SHIPPED").count() == 1


def test_t15_partial_return_declared_twice(scenario):
    s = scenario
    buyer, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    for a in ("accept", "prepare", "ship", "deliver"):
        act(seller, oid, a)
    item_id = buyer.get(f"/api/v1/orders/{oid}").data["items"][0]["id"]
    r = buyer.post(f"/api/v1/orders/{oid}/incidents", {"kind": "DAMAGED", "description": "4 cartons abîmés",
                                                       "lines": [{"order_item_id": item_id, "qty": 4}]}, format="json")
    assert r.status_code == 201
    inc = r.data["id"]
    # Buyer cannot complete while the incident is open
    assert act(buyer, oid, "complete").status_code == 409
    r = seller.post(f"/api/v1/incidents/{inc}", {"action": "resolve", "decision": "Reprise de 4 cartons", "version": 1}, format="json")
    assert r.status_code == 200
    assert bal(s["offer_a"]).physical_qty == 90  # resolution never restocks automatically
    body = {"order_item_id": item_id, "qty_received": 4, "qty_resaleable": 1, "client_key": "ret-1", "incident_id": inc}
    r = seller.post(f"/api/v1/orders/{oid}/returns", body, format="json")
    assert r.status_code == 201
    assert seller.post(f"/api/v1/orders/{oid}/returns", body, format="json").status_code == 200  # same declaration replayed
    r = seller.post(f"/api/v1/orders/{oid}/returns", {**body, "client_key": "ret-2", "qty_received": 7, "qty_resaleable": 0}, format="json")
    assert r.status_code == 409 and r.data["code"] == "RETURN_EXCEEDS_SHIPPED" and r.data["details"]["max_returnable"] == 6
    assert bal(s["offer_a"]).physical_qty == 91  # only resaleable units came back
    # buyer cannot declare a return receipt
    assert buyer.post(f"/api/v1/orders/{oid}/returns", {**body, "client_key": "b"}, format="json").status_code == 403


def test_incident_only_after_shipment(scenario):
    s = scenario
    buyer, orders = place(s)
    r = buyer.post(f"/api/v1/orders/{orders[0]['id']}/incidents", {"kind": "LATE", "description": "x"}, format="json")
    assert r.status_code == 409


def test_t16_subscription_expiry_during_order(scenario):
    s = scenario
    buyer, orders = place(s)
    from apps.subscriptions.models import Subscription
    from apps.subscriptions.services import expire_and_remind

    Subscription.objects.filter(organization=s["a"]).update(ends_at=timezone.now() - timedelta(minutes=1))
    expire_and_remind()
    seller = f.client_for(s["a_owner"], s["a"])
    oid = orders[0]["id"]
    for a in ("accept", "prepare", "ship"):
        assert act(seller, oid, a).status_code == 200  # current order processing still allowed
    assert buyer.get("/api/v1/offers").data["count"] == 1  # only B remains visible
    r = buyer.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": 10}, format="json")
    assert r.status_code == 409 and "SELLER_UNAVAILABLE" in r.data["details"]["problems"]


def test_t20_store_sale_cannot_go_below_reserved(scenario):
    s = scenario
    place(s)  # reserves 10 of 100
    wh = f.user()
    f.member(wh, s["a"], "WAREHOUSE")
    c = f.client_for(wh, s["a"])
    b = bal(s["offer_a"])
    url = f"/api/v1/seller/inventory/{s['offer_a'].id}/adjustments"
    r = c.post(url, {"physical_delta": -91, "reason": "STORE_SALE", "comment": "Vente comptoir", "expected_version": b.version,
                     "client_key": "a"}, format="json")
    assert r.status_code == 409 and r.data["code"] == "STOCK_BELOW_RESERVED"
    r = c.post(url, {"physical_delta": -90, "reason": "STORE_SALE", "comment": "Vente comptoir", "expected_version": b.version - 1,
                     "client_key": "b"}, format="json")
    assert r.status_code == 409 and r.data["code"] == "VERSION_CONFLICT"
    r = c.post(url, {"physical_delta": -90, "reason": "STORE_SALE", "comment": "", "expected_version": b.version,
                     "client_key": "c"}, format="json")
    assert r.status_code == 400
    r = c.post(url, {"physical_delta": -90, "reason": "STORE_SALE", "comment": "Vente comptoir", "expected_version": b.version,
                     "client_key": "d"}, format="json")
    assert r.status_code == 201 and r.data["balance"]["available_qty"] == 0 and r.data["balance"]["reserved_qty"] == 10
    from apps.inventory.services import reconcile

    assert reconcile(s["a"]) == []


def test_history_is_immutable_in_database(scenario):
    from django.db import DatabaseError, connection, transaction

    s = scenario
    place(s)
    m = StockMovement.objects.first()
    with pytest.raises(RuntimeError):
        m.save()
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("UPDATE inventory_stockmovement SET physical_delta = 999 WHERE id = %s", [m.id])
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
        cur.execute("DELETE FROM orders_orderevent")


def test_t21_refund_next_month_attributed_by_event_date(scenario):
    s = scenario
    _, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    for a in ("accept", "prepare", "ship"):
        act(seller, oid, a)
    act(seller, oid, "deliver")
    Order.objects.filter(pk=oid).update(handed_over_at=timezone.make_aware(timezone.datetime(2026, 1, 20, 10, 0)))
    v = seller.get(f"/api/v1/orders/{oid}").data["version"]
    pay = {"kind": "PAYMENT", "amount_millimes": 200000, "method": "ESPECES", "occurred_on": "2026-01-20", "version": v}
    r = seller.post(f"/api/v1/orders/{oid}/payments", pay, format="json")
    assert r.status_code == 400 and r.data["code"] == "AMOUNT_MISMATCH"
    pay["amount_millimes"] = 233000
    assert seller.post(f"/api/v1/orders/{oid}/payments", pay, format="json").status_code == 201
    v = seller.get(f"/api/v1/orders/{oid}").data["version"]
    ref = {**pay, "kind": "REFUND", "occurred_on": "2026-02-05", "version": v}
    assert seller.post(f"/api/v1/orders/{oid}/payments", ref, format="json").status_code == 201
    jan = seller.get("/api/v1/reports/metrics?from=2026-01-01&to=2026-01-31").data["metrics"]
    feb = seller.get("/api/v1/reports/metrics?from=2026-02-01&to=2026-02-28").data["metrics"]
    assert jan["delivered_volume_millimes"] == 233000 and jan["net_collected_millimes"] == 233000
    assert feb["delivered_volume_millimes"] == 0 and feb["net_collected_millimes"] == -233000
    assert Order.objects.get(pk=oid).payment_status == "REFUNDED"


def test_payment_requires_handover(scenario):
    s = scenario
    _, orders = place(s)
    seller = f.client_for(s["a_owner"], s["a"])
    r = seller.post(f"/api/v1/orders/{orders[0]['id']}/payments", {"kind": "PAYMENT", "amount_millimes": 233000, "method": "ESPECES",
                                                                  "occurred_on": "2026-01-20", "version": 1}, format="json")
    assert r.status_code == 409 and r.data["code"] == "NOT_HANDED_OVER"


def test_t22_reorder_with_archived_offer(scenario):
    s = scenario
    buyer, orders = place(s, qty_a=10, qty_b=3)
    a_order = next(o for o in orders if o["seller_name"] == "Grossiste A")
    b_order = next(o for o in orders if o["seller_name"] == "Grossiste B")
    f.client_for(s["a_owner"], s["a"]).post(f"/api/v1/seller/offers/{s['offer_a'].id}/archive")
    prev = buyer.get(f"/api/v1/orders/{a_order['id']}/reorder").data
    assert prev["lines"][0]["addable"] is False and "OFFER_ARCHIVED" in prev["lines"][0]["problems"]
    r = buyer.post(f"/api/v1/orders/{a_order['id']}/reorder", {}, format="json")
    assert r.status_code == 200 and r.data["added"] == [] and r.data["skipped"][0]["sku"] == "HUILE-12"
    count = Order.objects.count()
    # price change on B is shown before the cart is modified
    seller_b = f.client_for(s["b_owner"], s["b"])
    v = seller_b.get(f"/api/v1/seller/offers/{s['offer_b'].id}").data["version"]
    seller_b.patch(f"/api/v1/seller/offers/{s['offer_b'].id}", {"version": v, "base_price_millimes": 16000}, format="json")
    prev = buyer.get(f"/api/v1/orders/{b_order['id']}/reorder").data
    assert prev["previous_goods_millimes"] == 45000 and prev["new_goods_millimes"] == 48000 and prev["difference_millimes"] == 3000
    from apps.checkout.models import CartLine

    assert not CartLine.objects.exists()
    r = buyer.post(f"/api/v1/orders/{b_order['id']}/reorder", {}, format="json")
    assert r.data["added"] == [{"sku": "EAU-6", "qty": 3}]
    assert Order.objects.count() == count  # no automatic order


def test_buyer_cancellation_request_after_acceptance(scenario):
    s = scenario
    buyer, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    act(seller, oid, "accept")
    assert act(buyer, oid, "cancel").status_code == 409
    r = act(buyer, oid, "request_cancellation", reason="Erreur de quantité")
    assert r.status_code == 200 and Order.objects.get(pk=oid).status == "ACCEPTED"
    assert "Demande d'annulation" in seller.get(f"/api/v1/orders/{oid}/messages").data["results"][0]["body"]
    sales = f.user()
    f.member(sales, s["a"], "SALES")
    assert act(f.client_for(sales, s["a"]), oid, "seller_cancel", reason="ok").status_code == 403
    assert act(seller, oid, "seller_cancel", reason="Annulation à la demande du client").status_code == 200
    assert bal(s["offer_a"]).reserved_qty == 0


def test_admin_delivery_failed_intervention_is_audited(scenario):
    from apps.audit.models import AuditLog

    s = scenario
    _, orders = place(s)
    oid = orders[0]["id"]
    seller = f.client_for(s["a_owner"], s["a"])
    for a in ("accept", "prepare", "ship"):
        act(seller, oid, a)
    admin = f.client_for(f.admin_user())
    r = admin.post(f"/api/v1/admin/orders/{oid}/delivery-failed", {"reason": "Adresse introuvable"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "CANCELLED"
    assert AuditLog.objects.filter(action="ORDER_ADMIN_INTERVENTION").exists()
    assert f.client_for(s["a_owner"], s["a"]).post(f"/api/v1/admin/orders/{oid}/delivery-failed", {"reason": "x"}, format="json").status_code == 403
