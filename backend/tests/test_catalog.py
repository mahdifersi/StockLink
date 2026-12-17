import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from tests import factories as f

pytestmark = pytest.mark.django_db


def test_t23_compare_need_50_bottles(scenario):
    s = scenario
    c_seller, _ = f.seller("Grossiste C")
    f.zone(c_seller, "SFAX", fee=5000)
    offer_c = f.offer(c_seller, s["oil"], sku="HUILE-6", pieces=6, min_qty=1, step=1, price=13000, stock=40, sale_unit="PACK")
    c = f.client_for(s["buyer_user"], s["buyer"])
    r = c.get(f"/api/v1/products/{s['oil'].id}/offers?need_pieces=50")
    assert r.status_code == 200
    by_sku = {o["sku"]: o for o in r.data["offers"]}
    pa, pc = by_sku["HUILE-12"]["proposal"], by_sku["HUILE-6"]["proposal"]
    assert (pa["lots"], pa["pieces_delivered"], pa["surplus_pieces"], pa["goods_millimes"]) == (6, 72, 22, 144000)
    assert (pc["lots"], pc["pieces_delivered"], pc["surplus_pieces"], pc["goods_millimes"]) == (9, 54, 4, 117000)
    assert r.data["best"]["per_piece"] == str(s["offer_a"].id)
    assert r.data["best"]["goods_amount"] == str(offer_c.id)
    # default address known → delivery fees included in a separate ranking
    assert by_sku["HUILE-12"]["delivery"]["fee_millimes"] == 8000
    assert "total_with_fees" in r.data["best"]
    # an unavailable option is never ranked best
    from apps.inventory.models import InventoryBalance

    InventoryBalance.objects.filter(offer=offer_c).update(physical_qty=5)
    r = c.get(f"/api/v1/products/{s['oil'].id}/offers?need_pieces=50")
    assert r.data["best"]["goods_amount"] == str(s["offer_a"].id)


def test_search_filters_and_visibility(scenario):
    s = scenario
    hidden_seller, _ = f.seller("Sans abonnement", plan=None)
    f.offer(hidden_seller, s["oil"], sku="HIDDEN")
    f.offer(s["a"], f.product("Produit en attente", status="PENDING"), sku="PENDING-1")
    f.offer(s["a"], s["oil"], sku="UNPUB", published=False)
    c = f.client_for(s["buyer_user"], s["buyer"])
    skus = {o["sku"] for o in c.get("/api/v1/offers?page_size=100").data["results"]}
    assert skus == {"HUILE-12", "EAU-6"}
    assert [o["sku"] for o in c.get("/api/v1/offers?q=huile").data["results"]] == ["HUILE-12"]
    assert [o["sku"] for o in c.get("/api/v1/offers?q=06194000000017").data["results"]] == ["HUILE-12"]
    assert [o["sku"] for o in c.get("/api/v1/offers?category=boissons").data["results"]] == ["EAU-6"]
    assert [o["sku"] for o in c.get(f"/api/v1/offers?seller={s['b'].id}").data["results"]] == ["EAU-6"]
    # delivery filter: only A delivers to Sfax; B is pickup-only
    assert [o["sku"] for o in c.get("/api/v1/offers?governorate=SFAX&city=Sfax").data["results"]] == ["HUILE-12"]
    both = c.get("/api/v1/offers?governorate=SFAX&city=Sfax&include_pickup=1").data["results"]
    assert {o["sku"] for o in both} == {"HUILE-12", "EAU-6"}
    assert [o["sku"] for o in c.get("/api/v1/offers?sort=price_asc").data["results"]] == ["EAU-6", "HUILE-12"]
    assert c.get("/api/v1/offers?price_min=abc").status_code == 400
    # buyer never sees reserved quantities
    o = c.get("/api/v1/offers").data["results"][0]
    assert "reserved_qty" not in o and "physical_qty" not in o


def test_offer_list_query_count_is_bounded(scenario):
    s = scenario
    for i in range(30):
        f.offer(s["a"], f.product(f"Produit {i}"), sku=f"P-{i}", tiers=[(10, 1000)], price=2000)
    c = f.client_for(s["buyer_user"], s["buyer"])
    with CaptureQueriesContext(connection) as ctx:
        r = c.get("/api/v1/offers?page_size=50")
    assert r.data["count"] == 32
    assert len(ctx.captured_queries) <= 12, len(ctx.captured_queries)


def test_offer_tier_validation_and_pack_change(scenario):
    s = scenario
    c = f.client_for(s["a_owner"], s["a"])
    r = c.post("/api/v1/seller/offers", {"product_id": str(s["oil"].id), "sku": "NEW-1", "sale_unit": "CARTON", "pieces_per_unit": 12,
                                         "min_qty": 1, "step_qty": 1, "base_price_millimes": 20000,
                                         "tiers": [{"min_qty": 5, "unit_price_millimes": 21000}]}, format="json")
    assert r.status_code == 400 and r.data["code"] == "INVALID_TIERS"
    r = c.post("/api/v1/seller/offers", {"product_id": str(s["oil"].id), "sku": "HUILE-12", "sale_unit": "CARTON", "pieces_per_unit": 12,
                                         "min_qty": 1, "step_qty": 1, "base_price_millimes": 20000}, format="json")
    assert r.status_code == 409 and r.data["code"] == "SKU_TAKEN"
    v = c.get(f"/api/v1/seller/offers/{s['offer_a'].id}").data["version"]
    r = c.patch(f"/api/v1/seller/offers/{s['offer_a'].id}", {"version": v, "pieces_per_unit": 6}, format="json")
    assert r.status_code == 409 and r.data["code"] == "PACK_CHANGE_REQUIRES_NEW_OFFER"
    r = c.patch(f"/api/v1/seller/offers/{s['offer_a'].id}", {"version": v - 1, "lead_time_days": 2}, format="json")
    assert r.status_code == 409 and r.data["code"] == "VERSION_CONFLICT"


def test_offer_quota_enforced(scenario):
    s = scenario
    from apps.subscriptions.models import Plan

    Plan.objects.filter(code="pro").update(max_published_offers=1)
    c = f.client_for(s["a_owner"], s["a"])
    r = c.post("/api/v1/seller/offers", {"product_id": str(s["oil"].id), "sku": "Q-1", "sale_unit": "CARTON", "pieces_per_unit": 12,
                                         "min_qty": 1, "step_qty": 1, "base_price_millimes": 20000, "is_published": True}, format="json")
    assert r.status_code == 409 and r.data["code"] == "OFFER_QUOTA_EXCEEDED"
    r = c.post("/api/v1/seller/offers", {"product_id": str(s["oil"].id), "sku": "Q-1", "sale_unit": "CARTON", "pieces_per_unit": 12,
                                         "min_qty": 1, "step_qty": 1, "base_price_millimes": 20000, "is_published": False}, format="json")
    assert r.status_code == 201


def test_admin_product_review_and_merge(scenario):
    s = scenario
    pending = f.product("Huile tournesol 1L (doublon)", status="PENDING", submitted_by=s["a"])
    dup_offer = f.offer(s["a"], pending, sku="DUP-1")
    admin = f.client_for(f.admin_user())
    q = admin.get("/api/v1/admin/products?status=PENDING").data
    assert q["count"] == 1
    r = admin.post(f"/api/v1/admin/products/{pending.id}/review", {"decision": "MERGE", "merge_into": str(s["oil"].id)}, format="json")
    assert r.status_code == 200 and r.data["status"] == "MERGED"
    dup_offer.refresh_from_db()
    assert dup_offer.product_id == s["oil"].id
    from apps.audit.models import AuditLog

    assert AuditLog.objects.filter(action="PRODUCT_MERGED").exists()
    # buyers cannot use admin routes
    assert f.client_for(s["buyer_user"], s["buyer"]).get("/api/v1/admin/products").status_code == 403


def test_favorites_and_unavailable_flag(scenario):
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    assert c.post("/api/v1/favorites", {"offer_id": str(s["offer_a"].id)}, format="json").status_code == 201
    assert c.get("/api/v1/favorites").data[0]["unavailable"] is False
    s["offer_a"].is_published = False
    s["offer_a"].save()
    assert c.get("/api/v1/favorites").data[0]["unavailable"] is True


def test_unapproved_and_visitor_cannot_see_prices(scenario):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/v1/offers").status_code == 401
    pending, pu, _ = f.buyer(status="PENDING_REVIEW")
    assert f.client_for(pu, pending).get("/api/v1/offers").status_code == 403
    assert f.client_for(pu, pending).get(f"/api/v1/products/{scenario['oil'].id}/offers").status_code == 403
