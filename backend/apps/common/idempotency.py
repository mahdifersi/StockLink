"""Persistent idempotency keys.

Same key + same payload after success → stored response is replayed (even if the cart is now empty).
Same key + different payload → 409. Concurrent calls with the same key are serialized by the
unique row: INSERT ... ON CONFLICT DO NOTHING blocks until the first transaction ends.
Business failures roll the record back with the transaction, so a corrected retry can proceed.
"""

import hashlib
import json

from django.db import transaction

from apps.checkout.models import IdempotencyRecord
from apps.common.errors import conflict, invalid


def request_fingerprint(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def get_key(request):
    key = (request.headers.get("Idempotency-Key") or "").strip()
    if not key or len(key) > 100 or not all(c.isalnum() or c in "-_" for c in key):
        raise invalid("IDEMPOTENCY_KEY_REQUIRED", "En-tête Idempotency-Key manquant ou invalide.")
    return key


def run_idempotent(*, organization, user, operation, key, payload, fn):
    """Run fn() (which returns (status, body)) at most once per (organization, operation, key)."""
    h = request_fingerprint(payload)
    with transaction.atomic():
        IdempotencyRecord.objects.bulk_create(
            [
                IdempotencyRecord(
                    organization=organization, user=user, operation=operation, key=key, request_hash=h
                )
            ],
            ignore_conflicts=True,
        )
        rec = IdempotencyRecord.objects.select_for_update().get(
            organization=organization, operation=operation, key=key
        )
        if rec.request_hash != h or rec.user_id != user.id:
            raise conflict(
                "IDEMPOTENCY_KEY_REUSED",
                "Cette clé de validation a déjà servi pour une autre opération.",
            )
        if rec.response_status is not None:
            return rec.response_status, {**rec.response_body, "replayed": True}
        status, body = fn()
        rec.response_status = status
        rec.response_body = body
        rec.save(update_fields=["response_status", "response_body"])
        return status, {**body, "replayed": False}


def lookup(organization, operation, key):
    rec = IdempotencyRecord.objects.filter(organization=organization, operation=operation, key=key).first()
    if rec and rec.response_status is not None:
        return rec
    return None
