from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.common.views import AdminAPIView, OrgAPIView
from apps.messaging import services
from apps.messaging.models import EmailDelivery, Notification


def notif_data(n):
    return {
        "id": str(n.id),
        "kind": n.kind,
        "title": n.data.get("title", ""),
        "link": n.link,
        "read": n.read_at is not None,
        "created_at": n.created_at,
    }


class NotificationsView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Notifications")})
    def get(self, request):
        ctx = self.ctx
        qs = Notification.objects.filter(user=request.user)
        if ctx.organization:
            from django.db.models import Q

            qs = qs.filter(Q(organization=ctx.organization) | Q(organization__isnull=True))
        if request.query_params.get("unread") in ("1", "true"):
            qs = qs.filter(read_at__isnull=True)
        unread = qs.filter(read_at__isnull=True).count()
        resp = self.paginate(qs.order_by("-created_at", "id"), notif_data)
        resp.data["unread"] = unread
        return resp


class NotificationReadView(OrgAPIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request, notification_id=None):
        qs = Notification.objects.filter(user=request.user, read_at__isnull=True)
        if notification_id:
            qs = qs.filter(pk=notification_id)
        qs.update(read_at=timezone.now())
        return Response(status=204)


class AdminEmailsView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Journal des emails")})
    def get(self, request):
        qs = EmailDelivery.objects.select_related("event").order_by("-created_at", "-id")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return self.paginate(
            qs,
            lambda e: {
                "id": e.id,
                "event_type": e.event.event_type,
                "recipient": e.recipient,
                "subject": e.subject,
                "status": e.status,
                "attempts": e.attempts,
                "last_error": e.last_error,
                "created_at": e.created_at,
                "sent_at": e.sent_at,
            },
        )

    @extend_schema(request=None, responses={200: OpenApiResponse(description="Relance")})
    def post(self, request):
        from apps.audit.models import audit

        n = services.retry_failed()
        audit(request.user, "EMAIL_RETRY", request.user, count=n)
        return Response({"requeued": n})
