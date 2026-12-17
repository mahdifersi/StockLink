from django.conf import settings
from django.db import models

from apps.common.immutable import ImmutableModel


class AuditLog(ImmutableModel):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    action = models.CharField(max_length=60)
    target_type = models.CharField(max_length=40)
    target_id = models.CharField(max_length=64)
    public_reason = models.TextField(blank=True)
    internal_note = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["target_type", "target_id"]),
            models.Index(fields=["action", "created_at"]),
        ]
        ordering = ["-created_at", "-id"]


def audit(actor, action, target, /, organization=None, public_reason="", internal_note="", **data):
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        organization=organization,
        action=action,
        target_type=target.__class__.__name__,
        target_id=str(target.pk),
        public_reason=public_reason or "",
        internal_note=internal_note or "",
        data=data,
    )
