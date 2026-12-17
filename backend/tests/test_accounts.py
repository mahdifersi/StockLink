import re
import threading

import pytest
from django.core import mail
from django.db import connection
from rest_framework.test import APIClient

from apps.messaging.services import process_events, send_due_emails
from apps.organizations.models import Invitation, Membership
from tests import factories as f

pytestmark = pytest.mark.django_db


def _link(token_kind):
    process_events()
    send_due_emails()
    body = mail.outbox[-1].body
    return re.search(rf"{token_kind}\?token=([\w\-]+)", body).group(1)


def test_t01_registration_review_correction_approval(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = tmp_path
    seller_org, _ = f.seller("Fournisseur visible")
    f.zone(seller_org)
    f.offer(seller_org)
    admin = f.admin_user()
    c = APIClient()
    r = c.post("/api/v1/auth/register", {"email": "Epicier@Example.test", "password": "Tres-solide-2026", "first_name": "Amel",
                                         "last_name": "Ben Ali", "kind": "RETAILER"}, format="json")
    assert r.status_code == 201, r.data
    org_id = r.data["active_organization"]["id"]
    assert r.data["active_organization"]["status"] == "DRAFT"
    assert "legal_name" in r.data["active_organization"]["missing_fields"]
    c.defaults["HTTP_X_ORGANIZATION_ID"] = org_id
    # No price access before approval
    assert c.get("/api/v1/offers").status_code == 403
    # Invalid fields reported per field
    r = c.patch("/api/v1/organization", {"phone": "123", "governorate": "XX"}, format="json")
    assert r.status_code == 400 and set(r.data["details"]["fields"]) == {"phone", "governorate"}
    r = c.patch("/api/v1/organization", {"legal_name": "Épicerie Amel", "phone": "98 123 456", "governorate": "SFAX",
                                         "city": "Sfax", "address_line": "Rue Habib Thameur", "business_id": "1234567A"}, format="json")
    assert r.status_code == 200 and r.data["phone"] == "+21698123456" and r.data["missing_fields"] == []
    # Email must be verified before submission
    r = c.post("/api/v1/organization/submit")
    assert r.status_code == 409 and r.data["code"] == "EMAIL_NOT_VERIFIED"
    token = _link("verify-email")
    assert c.post("/api/v1/auth/verify-email", {"token": token}, format="json").status_code == 200
    # single use
    assert c.post("/api/v1/auth/verify-email", {"token": token}, format="json").status_code == 400
    assert c.post("/api/v1/organization/submit").status_code == 200
    assert c.get("/api/v1/offers").status_code == 403
    # Admin rejects with public reason + internal note
    a = f.client_for(admin)
    r = a.post(f"/api/v1/admin/organizations/{org_id}/review",
               {"decision": "REJECT", "public_reason": "Matricule illisible", "internal_note": "doc flou"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "REJECTED"
    me = c.get("/api/v1/me").data
    assert me["active_organization"]["public_reason"] == "Matricule illisible"
    assert "internal_note" not in str(me) and "doc flou" not in str(me)
    assert c.get("/api/v1/offers").status_code == 403
    # Correction then resubmission
    assert c.patch("/api/v1/organization", {"business_id": "7654321B"}, format="json").status_code == 200
    assert c.post("/api/v1/organization/submit").status_code == 200
    r = a.post(f"/api/v1/admin/organizations/{org_id}/review", {"decision": "APPROVE"}, format="json")
    assert r.data["status"] == "APPROVED"
    assert c.get("/api/v1/offers").status_code == 200
    assert c.get("/api/v1/offers").data["count"] == 1


def test_wholesaler_requires_document_and_trial_starts_once(tmp_path, settings):
    settings.PRIVATE_MEDIA_ROOT = tmp_path
    from django.core.files.uploadedfile import SimpleUploadedFile

    c = APIClient()
    r = c.post("/api/v1/auth/register", {"email": "gros@example.test", "password": "Tres-solide-2026", "first_name": "A",
                                         "last_name": "B", "kind": "WHOLESALER"}, format="json")
    org_id = r.data["active_organization"]["id"]
    c.defaults["HTTP_X_ORGANIZATION_ID"] = org_id
    c.patch("/api/v1/organization", {"legal_name": "Gros SARL", "phone": "71123456", "governorate": "TUNIS", "city": "Tunis",
                                     "address_line": "Rue 1", "business_id": "1111111A"}, format="json")
    assert "document" in c.get("/api/v1/organization").data["missing_fields"]
    # Active/disguised formats are refused
    bad = SimpleUploadedFile("rne.pdf", b"<html><script>x</script></html>", content_type="application/pdf")
    assert c.post("/api/v1/organization/documents", {"file": bad}).status_code == 400
    svg = SimpleUploadedFile("rne.svg", b"<svg/>", content_type="image/svg+xml")
    assert c.post("/api/v1/organization/documents", {"file": svg}).status_code == 400
    good = SimpleUploadedFile("rne.pdf", b"%PDF-1.4\n%test\n", content_type="application/pdf")
    r = c.post("/api/v1/organization/documents", {"file": good})
    assert r.status_code == 201
    doc_id = r.data["id"]
    # Another organization cannot download it
    other, other_user, _ = f.buyer()
    assert f.client_for(other_user, other).get(f"/api/v1/organization/documents/{doc_id}/download").status_code == 404
    from apps.accounts.models import User
    from apps.organizations.services import review

    User.objects.filter(email="gros@example.test").update(email_verified_at="2026-01-01T00:00:00Z")
    assert c.post("/api/v1/organization/submit").status_code == 200
    admin = f.admin_user()
    assert f.client_for(admin).get(f"/api/v1/organization/documents/{doc_id}/download").status_code == 200
    review(org_id, admin=admin, decision="APPROVE")
    from apps.subscriptions.models import Subscription

    assert Subscription.objects.filter(organization_id=org_id, plan__code="trial").count() == 1
    review(org_id, admin=admin, decision="SUSPEND", public_reason="Contrôle")
    review(org_id, admin=admin, decision="REINSTATE")
    assert Subscription.objects.filter(organization_id=org_id).count() == 1  # trial only once


def test_public_registration_never_grants_platform_role():
    c = APIClient()
    r = c.post("/api/v1/auth/register", {"email": "x@example.test", "password": "Tres-solide-2026", "first_name": "A",
                                         "last_name": "B", "kind": "RETAILER", "is_platform_admin": True, "is_staff": True}, format="json")
    assert r.status_code == 201 and r.data["user"]["is_platform_admin"] is False
    assert f.client_for(__import__("apps.accounts.models", fromlist=["User"]).User.objects.get(email="x@example.test")).get(
        "/api/v1/admin/organizations").status_code == 403


def test_csrf_enforced_on_login_and_mutations():
    u = f.user("csrf@example.test")
    c = APIClient(enforce_csrf_checks=True)
    r = c.post("/api/v1/auth/login", {"email": u.email, "password": f.PASSWORD}, format="json")
    assert r.status_code == 403 and r.data["code"] == "CSRF_FAILED"
    c.get("/api/v1/auth/csrf")
    token = c.cookies["csrftoken"].value
    r = c.post("/api/v1/auth/login", {"email": u.email, "password": f.PASSWORD}, format="json", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200
    assert r.cookies["sessionid"]["httponly"]


def test_login_rate_limit_and_neutral_reset():
    u = f.user("rl@example.test")
    c = APIClient()
    for _ in range(5):
        assert c.post("/api/v1/auth/login", {"email": u.email, "password": "wrong"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/login", {"email": u.email, "password": f.PASSWORD}, format="json").status_code == 429
    r1 = c.post("/api/v1/auth/password-reset", {"email": "rl@example.test"}, format="json")
    r2 = c.post("/api/v1/auth/password-reset", {"email": "nobody@example.test"}, format="json")
    assert r1.status_code == r2.status_code == 202 and r1.data == r2.data


def test_password_reset_flow_single_use():
    u = f.user("reset@example.test")
    c = APIClient()
    c.post("/api/v1/auth/password-reset", {"email": u.email}, format="json")
    token = _link("reset-password")
    r = c.post("/api/v1/auth/password-reset/confirm", {"token": token, "password": "Nouveau-mot-2026"}, format="json")
    assert r.status_code == 200
    assert c.post("/api/v1/auth/password-reset/confirm", {"token": token, "password": "Encore-autre-2026"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/login", {"email": u.email, "password": "Nouveau-mot-2026"}, format="json").status_code == 200


def test_t17_switch_org_and_revocation_no_leak():
    u = f.user("multi@example.test")
    shop1, _, _ = f.buyer("Boutique 1")
    shop2, owner2, _ = f.buyer("Boutique 2")
    f.member(u, shop1, "OWNER")
    m2 = f.member(u, shop2, "BUYER")
    c = f.client_for(u, shop1)
    assert c.get("/api/v1/me").data["active_organization"]["id"] == str(shop1.id)
    r = c.post("/api/v1/me/active-organization", {"organization_id": str(shop2.id)}, format="json")
    assert r.status_code == 200 and r.data["active_organization"]["id"] == str(shop2.id)
    assert r.data["active_organization"]["role"] == "BUYER"
    # Revocation by owner of shop2 applies on the very next request of the existing session
    o2 = f.client_for(owner2, shop2)
    assert o2.post(f"/api/v1/organization/members/{m2.id}/revoke").status_code == 200
    me = c.get("/api/v1/me").data
    assert me["active_organization"]["id"] == str(shop1.id)  # fell back to remaining membership
    assert all(m["id"] != str(shop2.id) for m in me["memberships"])
    assert c.post("/api/v1/me/active-organization", {"organization_id": str(shop2.id)}, format="json").status_code == 404


def test_t24_two_tabs_on_different_orgs():
    s = f.reference_scenario()
    u = s["buyer_user"]
    other, _, _ = f.buyer("Autre boutique")
    f.member(u, other, "BUYER")
    tab1 = f.client_for(u, s["buyer"])  # tab 1 page loaded for `buyer` → sends its id
    # tab 2 shares the same browser session cookie and switches it to `other`
    tab2 = APIClient()
    tab2.cookies = tab1.cookies
    tab2.defaults["HTTP_X_ORGANIZATION_ID"] = str(s["buyer"].id)
    tab2.post("/api/v1/me/active-organization", {"organization_id": str(other.id)}, format="json")
    # tab 1 still sends the old organization header → blocked, nothing written
    r = tab1.put(f"/api/v1/cart/lines/{s['offer_a'].id}", {"qty": 2}, format="json")
    assert r.status_code == 409 and r.data["code"] == "ORG_MISMATCH"
    from apps.checkout.models import CartLine

    assert CartLine.objects.count() == 0
    # after reloading, tab 1 writes for the organization actually active
    tab1.defaults["HTTP_X_ORGANIZATION_ID"] = str(other.id)
    assert tab1.get("/api/v1/me").data["active_organization"]["id"] == str(other.id)


def test_last_owner_cannot_be_removed():
    shop, owner, _ = f.buyer()
    m = Membership.objects.get(user=owner, organization=shop)
    c = f.client_for(owner, shop)
    r = c.post(f"/api/v1/organization/members/{m.id}/revoke")
    assert r.status_code == 409 and r.data["code"] == "LAST_OWNER"
    r = c.patch(f"/api/v1/organization/members/{m.id}", {"role": "BUYER"}, format="json")
    assert r.status_code == 409


def test_invitation_expiry_revocation_and_transfer():
    from datetime import timedelta

    from django.utils import timezone

    s, owner = f.seller()
    c = f.client_for(owner, s)
    r = c.post("/api/v1/organization/invitations", {"email": "sales@example.test", "role": "SALES"}, format="json")
    assert r.status_code == 201
    token = _link("invitation")
    Invitation.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert APIClient().post("/api/v1/invitations/accept", {"token": token, "password": "Tres-solide-2026"}, format="json").status_code == 400
    c.post("/api/v1/organization/invitations", {"email": "sales@example.test", "role": "SALES"}, format="json")
    token = _link("invitation")
    inv = Invitation.objects.get(status="PENDING")
    assert c.post(f"/api/v1/organization/invitations/{inv.id}/revoke").status_code == 200
    assert APIClient().post("/api/v1/invitations/accept", {"token": token, "password": "Tres-solide-2026"}, format="json").status_code == 400
    c.post("/api/v1/organization/invitations", {"email": "sales@example.test", "role": "SALES"}, format="json")
    token = _link("invitation")
    new = APIClient()
    r = new.post("/api/v1/invitations/accept", {"token": token, "password": "Tres-solide-2026", "first_name": "S"}, format="json")
    assert r.status_code == 200 and r.data["active_organization"]["role"] == "SALES"
    sales_m = Membership.objects.get(user__email="sales@example.test")
    r = c.post("/api/v1/organization/transfer-ownership", {"membership_id": sales_m.id}, format="json")
    assert r.status_code == 200
    assert Membership.objects.get(pk=sales_m.pk).role == "OWNER"
    assert Membership.objects.get(user=owner, organization=s).role == "SALES"


@pytest.mark.django_db(transaction=True)
def test_t26_two_invitations_for_last_seat():
    from apps.organizations.services import accept_invitation, invite

    s, owner = f.seller(plan="trial")  # trial: 2 active members, owner included → one seat left
    _, raw1 = invite(s, email="one@example.test", role="SALES", actor=owner)
    _, raw2 = invite(s, email="two@example.test", role="WAREHOUSE", actor=owner)
    barrier = threading.Barrier(2)
    results = []

    def run(raw):
        try:
            barrier.wait()
            accept_invitation(raw, password="Tres-solide-2026")
            results.append("ok")
        except Exception as exc:  # BusinessError expected for the loser
            results.append(getattr(exc, "code", repr(exc)))
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(r,)) for r in (raw1, raw2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["MEMBER_QUOTA_EXCEEDED", "ok"]
    assert Membership.objects.filter(organization=s, status="ACTIVE").count() == 2


def test_guided_tour_is_remembered_per_profile():
    b, u, _ = f.buyer()
    c = f.client_for(u, b)
    assert c.get("/api/v1/me").data["user"]["tutorials_seen"] == []
    r = c.post("/api/v1/me/tutorial", {"key": "RETAILER", "outcome": "skipped"}, format="json")
    assert r.status_code == 200 and r.data["user"]["tutorials_seen"] == ["RETAILER"]
    again = c.post("/api/v1/me/tutorial", {"key": "RETAILER", "outcome": "completed"}, format="json")
    assert again.data["user"]["tutorials_seen"] == ["RETAILER"]  # idempotent
    c.post("/api/v1/me/tutorial", {"key": "WHOLESALER", "outcome": "completed"}, format="json")
    assert c.get("/api/v1/me").data["user"]["tutorials_seen"] == ["RETAILER", "WHOLESALER"]
    reset = c.post("/api/v1/me/tutorial", {"key": "RETAILER", "outcome": "skipped", "seen": False}, format="json")
    assert reset.data["user"]["tutorials_seen"] == ["WHOLESALER"]
    assert c.post("/api/v1/me/tutorial", {"key": "ANYTHING", "outcome": "skipped"}, format="json").status_code == 400
    from rest_framework.test import APIClient

    assert APIClient().post("/api/v1/me/tutorial", {"key": "RETAILER", "outcome": "skipped"}, format="json").status_code in (401, 403)
