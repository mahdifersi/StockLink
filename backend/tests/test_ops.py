"""Operations: health probes, structured access log, cache headers."""

import json
import logging

import pytest

from apps.common.logging import JsonFormatter

from . import factories as f

pytestmark = pytest.mark.django_db


def test_health_live_and_ready(client):
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 200 and r.json()["database"] == "up"


def test_access_log_is_structured_without_query_string(caplog):
    b, u, _ = f.buyer()
    c = f.client_for(u, b)
    with caplog.at_level(logging.INFO, logger="stocklink.request"):
        r = c.get("/api/v1/offers", {"q": "secret-search-term"})
    assert r["Cache-Control"] == "no-store"
    rec = next(x for x in caplog.records if x.name == "stocklink.request")
    line = json.loads(JsonFormatter().format(rec))
    assert line["path"] == "/api/v1/offers" and line["status"] == 200 and line["method"] == "GET"
    assert line["request_id"] == r["X-Request-Id"]
    assert line["user_id"] == u.pk and line["org_id"] == str(b.id)
    assert line["duration_ms"] >= 0
    assert "secret-search-term" not in json.dumps(line)


def test_health_probes_are_not_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="stocklink.request"):
        client.get("/api/v1/health/ready")
    assert not [x for x in caplog.records if x.name == "stocklink.request"]


def test_malformed_identifiers_are_input_errors_not_500():
    b, u, _ = f.buyer()
    c = f.client_for(u, b)
    for r in (
        c.get("/api/v1/offers", {"seller": "abc"}),
        c.get("/api/v1/offers", {"product": "abc"}),
        c.post("/api/v1/favorites", {"offer_id": "abc"}, format="json"),
        c.post("/api/v1/me/active-organization", {"organization_id": "abc"}, format="json"),
        c.post("/api/v1/checkout/confirm", {"quote_id": "abc"}, format="json", HTTP_IDEMPOTENCY_KEY="k1"),
        c.get("/api/v1/offers", {"price_min": "1e9999"}),
    ):
        assert r.status_code == 400, (r.status_code, r.data)
        assert r.data["code"] in ("VALIDATION_ERROR",) and "request_id" in r.data


def test_ready_returns_503_without_details_when_database_fails(client, monkeypatch):
    from django.db import connection
    from django.db.utils import OperationalError

    def boom(*a, **k):
        raise OperationalError("could not connect to server: secret-host:5432")

    monkeypatch.setattr(connection, "cursor", boom)
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json() == {"status": "unavailable", "database": "down"}  # no host, driver or stack trace
