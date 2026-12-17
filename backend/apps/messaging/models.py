import uuid

from django.conf import settings
from django.db import models


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    author_organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, related_name="+"
    )
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["order", "created_at"])]


class MessageReadState(models.Model):
    order = models.ForeignKey("orders.Order", on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    last_read_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "user"], name="uniq_read_state")]


class OutboxEvent(models.Model):
    """Written in the same transaction as the business change; processed by `process_outbox`."""

    class Status(models.TextChoices):
        PENDING = "PENDING"
        DONE = "DONE"

    id = models.BigAutoField(primary_key=True)
    event_type = models.CharField(max_length=40)
    dedupe_key = models.CharField(max_length=160, unique=True)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "id"], name="outbox_pending_idx")]


class Notification(models.Model):
    """In-app notification. Unique per (event, recipient) — channel 'inapp'."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    organization = models.ForeignKey(
        "organizations.Organization", null=True, on_delete=models.CASCADE, related_name="+"
    )
    event = models.ForeignKey(OutboxEvent, on_delete=models.PROTECT, related_name="notifications")
    kind = models.CharField(max_length=40)
    data = models.JSONField(default=dict)
    link = models.CharField(max_length=200, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="uniq_notification_event_user")]
        indexes = [models.Index(fields=["user", "read_at"])]


class EmailDelivery(models.Model):
    """Email channel. Unique per (event, recipient); retried with backoff, failures journaled."""

    class Status(models.TextChoices):
        PENDING = "PENDING"
        SENT = "SENT"
        FAILED = "FAILED"

    event = models.ForeignKey(OutboxEvent, on_delete=models.PROTECT, related_name="emails")
    recipient = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "recipient"], name="uniq_email_event_recipient")
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="email_due_idx")]


def enqueue(event_type, dedupe_key, **payload):
    """Idempotent: a second call with the same key is ignored."""
    obj, _ = OutboxEvent.objects.get_or_create(
        dedupe_key=dedupe_key[:160], defaults={"event_type": event_type, "payload": payload}
    )
    return obj
