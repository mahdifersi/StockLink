from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import SellerOffer
from apps.organizations.models import Membership
from apps.subscriptions.models import Subscription, SubscriptionReceipt
from apps.subscriptions.services import expire_and_remind
from tests import factories as f

pytestmark = pytest.mark.django_db


def test_expiry_hides_offers_then_renewal_restores_only_eligible(scenario):
    s = scenario
    unpublished = f.offer(s["a"], s["oil"], sku="OFF", published=False)
    Subscription.objects.filter(organization=s["a"]).update(ends_at=timezone.now() - timedelta(seconds=1))
    assert expire_and_remind()["expired"] == 1
    c = f.client_for(s["buyer_user"], s["buyer"])
    assert {o["sku"] for o in c.get("/api/v1/offers").data["results"]} == {"EAU-6"}
    admin = f.client_for(f.admin_user())
    r = admin.post(f"/api/v1/admin/organizations/{s['a'].id}/renew", {"plan_code": "essentiel", "method": "VIREMENT", "reference": "VIR-1"},
                   format="json")
    assert r.status_code == 200 and r.data["receipt"]["amount_millimes"] == 49000
    assert {o["sku"] for o in c.get("/api/v1/offers").data["results"]} == {"EAU-6", "HUILE-12"}
    assert not SellerOffer.objects.get(pk=unpublished.pk).is_published
    assert Subscription.objects.filter(organization=s["a"]).count() == 2  # history kept


def test_reminders_sent_once(scenario):
    s = scenario
    Subscription.objects.filter(organization=s["a"]).update(ends_at=timezone.now() + timedelta(days=6))
    assert expire_and_remind()["reminders"] == 1
    assert expire_and_remind()["reminders"] == 0
    Subscription.objects.filter(organization=s["a"]).update(ends_at=timezone.now() + timedelta(hours=20))
    assert expire_and_remind()["reminders"] == 1


def test_downgrade_requires_selection_and_keeps_data(scenario):
    s = scenario
    for i in range(3):
        f.offer(s["a"], s["oil"], sku=f"K-{i}")
    sales = f.user()
    m_sales = f.member(sales, s["a"], "SALES")
    wh = f.user()
    f.member(wh, s["a"], "WAREHOUSE")
    from apps.subscriptions.models import Plan

    Plan.objects.filter(code="essentiel").update(max_published_offers=2, max_active_members=2)
    c = f.client_for(s["a_owner"], s["a"])
    r = c.post("/api/v1/seller/plan-requests", {"plan_code": "essentiel"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "SELECTION_REQUIRED"
    keep = [str(s["offer_a"].id), str(SellerOffer.objects.get(sku="K-0").id)]
    r = c.post("/api/v1/seller/plan-requests", {"plan_code": "essentiel", "keep_offer_ids": keep,
                                                "keep_membership_ids": [m_sales.id]}, format="json")
    assert r.status_code == 201, r.data
    admin = f.client_for(f.admin_user())
    r = admin.post(f"/api/v1/admin/plan-requests/{r.data['id']}/decision", {"decision": "ACTIVATE", "method": "VIREMENT"}, format="json")
    assert r.status_code == 200
    published = set(SellerOffer.objects.filter(seller=s["a"], is_published=True).values_list("id", flat=True))
    assert {str(i) for i in published} == set(keep)
    assert SellerOffer.objects.filter(seller=s["a"]).count() == 4  # nothing deleted
    assert Membership.objects.get(user=wh).status == "SUSPENDED_BY_PLAN"
    assert SubscriptionReceipt.objects.count() == 1
    usage = c.get("/api/v1/seller/subscription").data["usage"]
    assert usage == {"published_offers": 2, "active_members": 2, "max_published_offers": 2, "max_active_members": 2}


def test_t16_regression_checkout_blocked_for_expired_seller_in_quote(scenario):
    """Subscription settings are part of checkout non-regression (section 16)."""
    s = scenario
    c = f.client_for(s["buyer_user"], s["buyer"])
    c.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": 10}, format="json")
    from tests.helpers import confirm, quote

    q = quote(c, [{"seller_id": str(s["a"].id), "method": "DELIVERY", "address_id": str(s["address"].id)}]).data
    Subscription.objects.filter(organization=s["a"]).update(ends_at=timezone.now() - timedelta(seconds=1))
    r = confirm(c, q, f.key())
    assert r.status_code == 409 and r.data["code"] == "CHECKOUT_BLOCKED"
    assert "SELLER_UNAVAILABLE" in r.data["details"]["groups"][0]["lines"][0]["problems"]
