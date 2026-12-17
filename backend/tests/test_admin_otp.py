"""Second factor (TOTP) for platform administrators — spec §13."""

import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.accounts import totp
from apps.accounts.models import User
from apps.audit.models import AuditLog

from . import factories as f

pytestmark = pytest.mark.django_db

STOCKLINK_2FA = {**__import__("django.conf").conf.settings.STOCKLINK, "ADMIN_2FA_REQUIRED": True}


def test_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1, T=59 s → 94287082 (8 digits) → 287082 on 6 digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32("12345678901234567890")
    assert totp.code_at(secret, 1) == "287082"
    assert totp.match_step(secret, "287082", now=59) == 1
    assert totp.match_step(secret, "287082", now=59, last_used_step=1) is None  # no replay
    assert totp.match_step(secret, "12345", now=59) is None


def login(c, u):
    r = c.post("/api/v1/auth/login", {"email": u.email, "password": f.PASSWORD}, format="json")
    assert r.status_code == 200, r.data
    return r.data


@override_settings(STOCKLINK=STOCKLINK_2FA)
def test_admin_needs_enrolment_then_code_each_login():
    from rest_framework.test import APIClient

    admin = f.admin_user()
    c = APIClient()
    me = login(c, admin)
    assert me["user"]["otp"] == {"required": True, "enrolled": False, "verified": False}
    blocked = c.get("/api/v1/admin/dashboard")
    assert blocked.status_code == 403 and blocked.json()["code"] == "OTP_REQUIRED"

    setup = c.post("/api/v1/auth/otp/setup").data
    assert setup["otpauth_uri"].startswith("otpauth://totp/StockLink:")
    assert c.post("/api/v1/auth/otp/verify", {"code": "000000"}, format="json").data["code"] == "OTP_INVALID"
    code = totp.code_at(setup["secret"], totp.current_step())
    ok = c.post("/api/v1/auth/otp/verify", {"code": code}, format="json")
    assert ok.status_code == 200 and ok.data["user"]["otp"]["verified"] is True
    assert c.get("/api/v1/admin/dashboard").status_code == 200
    assert AuditLog.objects.filter(action="admin.otp_enrolled").count() == 1
    # Enrolment is final: the secret cannot be read again.
    assert c.post("/api/v1/auth/otp/setup").status_code == 409
    # Same code cannot be replayed, and a new login asks for a code again.
    c2 = APIClient()
    login(c2, admin)
    assert c2.get("/api/v1/admin/dashboard").json()["code"] == "OTP_REQUIRED"
    assert c2.post("/api/v1/auth/otp/verify", {"code": code}, format="json").data["code"] == "OTP_INVALID"


@override_settings(STOCKLINK=STOCKLINK_2FA)
def test_otp_attempts_are_limited():
    from rest_framework.test import APIClient

    admin = f.admin_user()
    c = APIClient()
    login(c, admin)
    c.post("/api/v1/auth/otp/setup")
    codes = [c.post("/api/v1/auth/otp/verify", {"code": "000000"}, format="json").status_code for _ in range(6)]
    assert codes[-1] == 429


@override_settings(STOCKLINK=STOCKLINK_2FA)
def test_non_admin_unaffected_and_cannot_enrol():
    b, u, _ = f.buyer()
    c = f.client_for(u, b)
    assert "otp" not in c.get("/api/v1/me").data["user"]
    assert c.post("/api/v1/auth/otp/setup").status_code == 403


def test_reset_command_clears_and_audits():
    admin = f.admin_user()
    admin.totp_secret = totp.generate_secret()
    admin.save()
    call_command("reset_admin_otp", admin.email)
    admin = User.objects.get(pk=admin.pk)
    assert admin.totp_secret == "" and admin.totp_confirmed_at is None
    assert AuditLog.objects.filter(action="admin.otp_reset", target_id=str(admin.pk)).exists()


def test_second_factor_is_forced_in_production(monkeypatch):
    import importlib

    import config.settings as s

    monkeypatch.setenv("STOCKLINK_ENV", "production")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 50)
    monkeypatch.setenv("DJANGO_DEBUG", "false")
    monkeypatch.delenv("STOCKLINK_ADMIN_2FA_REQUIRED", raising=False)
    try:
        prod = importlib.reload(s)
        assert prod.STOCKLINK["ADMIN_2FA_REQUIRED"] is True
        assert prod.STOCKLINK["DEMO_ALLOWED"] is False
    finally:
        monkeypatch.undo()
        importlib.reload(s)


@override_settings(STOCKLINK=STOCKLINK_2FA)
def test_no_admin_capability_without_second_factor(tmp_path):
    """Direct is_platform_admin checks in views/services (incidents, messages, documents) are covered too."""
    from rest_framework.test import APIClient

    admin = f.admin_user()
    c = APIClient()
    login(c, admin)
    for path in (
        "/api/v1/incidents?scope=platform",
        "/api/v1/admin/organizations",
        "/api/v1/orders",
        "/api/v1/organization/documents/00000000-0000-0000-0000-000000000000/download",
    ):
        r = c.get(path)
        assert r.status_code == 403 and r.json()["code"] == "OTP_REQUIRED", path
    # Still allowed: context, logout, enrolment.
    assert c.get("/api/v1/me").status_code == 200
    assert c.post("/api/v1/auth/otp/setup").status_code == 200
