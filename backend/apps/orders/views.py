from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.audit.models import audit
from apps.common.errors import forbidden, invalid, not_found
from apps.common.uploads import private_file_response, validate_and_store
from apps.common.views import AdminAPIView, OrgAPIView
from apps.messaging.models import Message, MessageReadState
from apps.orders import documents, services
from apps.orders.models import Incident, IncidentAttachment, Order, PaymentEvent
from apps.orders.serializers import incident_summary, order_detail, order_summary

SORTS = {
    "newest": ["-submitted_at", "-id"],
    "oldest": ["submitted_at", "id"],
    "deadline": ["accept_deadline", "id"],
    "amount_desc": ["-total_millimes", "id"],
}


class TransitionSerializer(serializers.Serializer):
    action = serializers.CharField(max_length=40)
    version = serializers.IntegerField()
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    delivered_on = serializers.DateField(required=False)


class PaymentSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=PaymentEvent.Kind.choices)
    amount_millimes = serializers.IntegerField(min_value=1)
    method = serializers.ChoiceField(choices=["ESPECES", "CHEQUE", "VIREMENT", "TRAITE", "AUTRE"])
    occurred_on = serializers.DateField()
    reference = serializers.CharField(required=False, allow_blank=True, max_length=80)
    version = serializers.IntegerField()


class IncidentLineSerializer(serializers.Serializer):
    order_item_id = serializers.IntegerField()
    qty = serializers.IntegerField(min_value=1)


class IncidentSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Incident.Kind.choices)
    description = serializers.CharField(max_length=4000)
    lines = IncidentLineSerializer(many=True, required=False)


class ReturnSerializer(serializers.Serializer):
    order_item_id = serializers.IntegerField()
    qty_received = serializers.IntegerField(min_value=1)
    qty_resaleable = serializers.IntegerField(min_value=0)
    client_key = serializers.CharField(max_length=64)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=240)
    incident_id = serializers.UUIDField(required=False, allow_null=True)


class MessageSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)


def order_queryset_for(ctx):
    org = ctx.organization
    if ctx.has("buy.view") and org.kind == "RETAILER":
        return Order.objects.filter(buyer=org), services.BUYER
    if ctx.has("orders.view") and org.kind == "WHOLESALER":
        return Order.objects.filter(seller=org), services.SELLER
    raise forbidden()


def unread_count(order, user):
    state = MessageReadState.objects.filter(order=order, user=user).first()
    qs = Message.objects.filter(order=order).exclude(author=user)
    if state:
        qs = qs.filter(created_at__gt=state.last_read_at)
    return qs.count()


class OrderListView(OrgAPIView):
    @extend_schema(
        operation_id="orders_list",
        parameters=[
            OpenApiParameter("status", str),
            OpenApiParameter("q", str),
            OpenApiParameter("from", str),
            OpenApiParameter("to", str),
            OpenApiParameter("sort", str),
            OpenApiParameter("payment_status", str),
        ],
        responses={200: OpenApiResponse(description="Commandes paginées")},
    )
    def get(self, request):
        ctx = self.ctx
        if not ctx.organization:
            raise forbidden()
        ctx.require_can_operate()
        qs, side = order_queryset_for(ctx)
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("payment_status"):
            qs = qs.filter(payment_status=p["payment_status"])
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(
                Q(reference__icontains=q) | Q(buyer_name__icontains=q) | Q(seller_name__icontains=q)
            )
        if p.get("from"):
            qs = qs.filter(submitted_at__date__gte=p["from"])
        if p.get("to"):
            qs = qs.filter(submitted_at__date__lte=p["to"])
        qs = qs.order_by(*SORTS.get(p.get("sort", "newest"), SORTS["newest"]))
        amounts = ctx.has("amounts.view")
        return self.paginate(qs, lambda o: order_summary(o, side, amounts, services.allowed_actions(o, ctx)))


class OrderDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Commande")})
    def get(self, request, order_id):
        ctx = self.ctx
        order = services.scoped_order(order_id, ctx)
        side = services.side_of(order, ctx)
        if side == services.SELLER and not ctx.has("orders.view"):
            raise forbidden()
        if side == services.BUYER and not ctx.has("buy.view"):
            raise forbidden()
        order = Order.objects.prefetch_related("items", "payment_events", "incidents").get(pk=order.pk)
        return Response(
            order_detail(
                order,
                side,
                ctx.has("amounts.view"),
                services.allowed_actions(order, ctx),
                unread_count(order, request.user),
            )
        )


class OrderTransitionView(OrgAPIView):
    @extend_schema(request=TransitionSerializer, responses={200: OpenApiResponse(description="Commande")})
    def post(self, request, order_id):
        ctx = self.ctx
        s = TransitionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["action"] == "request_cancellation":
            services.request_cancellation(order_id, ctx, d.get("reason", ""))
        else:
            if d["action"] in ("expire", "admin_delivery_failed"):
                raise forbidden()
            services.transition(
                order_id,
                d["action"],
                ctx=ctx,
                version=d["version"],
                reason=d.get("reason", ""),
                delivered_on=d.get("delivered_on"),
            )
        order = Order.objects.prefetch_related("items", "payment_events", "incidents").get(pk=order_id)
        side = services.side_of(order, ctx)
        return Response(
            order_detail(
                order,
                side,
                ctx.has("amounts.view"),
                services.allowed_actions(order, ctx),
                unread_count(order, request.user),
            )
        )


class OrderPaymentView(OrgAPIView):
    @extend_schema(
        request=PaymentSerializer, responses={201: OpenApiResponse(description="Événement déclaré")}
    )
    def post(self, request, order_id):
        ctx = self.ctx
        s = PaymentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        ev = services.record_payment(
            order_id,
            ctx,
            kind=d["kind"],
            amount_millimes=d["amount_millimes"],
            method=d["method"],
            occurred_on=d["occurred_on"],
            reference=d.get("reference", ""),
            version=d["version"],
        )
        return Response(
            {
                "kind": ev.kind,
                "amount_millimes": ev.amount_millimes,
                "occurred_on": ev.occurred_on,
                "declared": True,
            },
            status=201,
        )


class OrderDocumentView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="PDF")})
    def get(self, request, order_id, kind):
        ctx = self.ctx
        order = services.scoped_order(order_id, ctx)
        if kind not in ("purchase_order", "delivery_note"):
            raise not_found()
        side = services.side_of(order, ctx)
        if side == services.SELLER and not ctx.has("orders.view"):
            raise forbidden()
        if kind == "purchase_order" and not ctx.has("amounts.view"):
            raise forbidden("Ce document contient des montants.", code="AMOUNTS_HIDDEN")
        pdf = documents.build(Order.objects.prefetch_related("items").get(pk=order.pk), kind)
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{order.reference}-{kind}.pdf"'
        resp["Cache-Control"] = "private, no-store"
        return resp


class ReorderView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Aperçu des écarts")})
    def get(self, request, order_id):
        ctx = self.ctx
        ctx.require_buyer("buy.order")
        return Response(services.reorder_preview(order_id, ctx))

    @extend_schema(request=None, responses={200: OpenApiResponse(description="Panier préparé")})
    def post(self, request, order_id):
        ctx = self.ctx
        ctx.require_buyer("buy.order")
        ctx.require_approved()
        offer_ids = request.data.get("offer_ids")
        return Response(services.reorder_apply(order_id, ctx, offer_ids))


class OrderReturnsView(OrgAPIView):
    @extend_schema(
        request=ReturnSerializer, responses={201: OpenApiResponse(description="Retour enregistré")}
    )
    def post(self, request, order_id):
        ctx = self.ctx
        s = ReturnSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        r, created = services.receive_return(
            order_id,
            ctx,
            order_item_id=d["order_item_id"],
            qty_received=d["qty_received"],
            qty_resaleable=d["qty_resaleable"],
            client_key=d["client_key"],
            comment=d.get("comment", ""),
            incident_id=d.get("incident_id"),
        )
        return Response(
            {
                "id": r.id,
                "qty_received": r.qty_received,
                "qty_resaleable": r.qty_resaleable,
                "created": created,
            },
            status=201 if created else 200,
        )


class OrderIncidentsView(OrgAPIView):
    @extend_schema(request=IncidentSerializer, responses={201: OpenApiResponse(description="Incident")})
    def post(self, request, order_id):
        ctx = self.ctx
        s = IncidentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        inc = services.open_incident(
            order_id, ctx, kind=d["kind"], description=d["description"], lines=d.get("lines", [])
        )
        return Response(incident_summary(inc), status=201)


def incident_detail(inc, side):
    return {
        **incident_summary(inc),
        "order_reference": inc.order.reference,
        "buyer_name": inc.order.buyer_name,
        "seller_name": inc.order.seller_name,
        "description": inc.description,
        "decision": inc.decision,
        "side": side,
        "lines": [
            {
                "order_item_id": li.order_item_id,
                "sku": li.order_item.sku,
                "name_fr": li.order_item.product_name_fr,
                "qty": li.qty,
                "shipped_qty": li.order_item.qty,
                "returned_qty": li.order_item.returned_qty,
            }
            for li in inc.lines.select_related("order_item")
        ],
        "messages": [
            {
                "id": m.id,
                "body": m.body,
                "author": m.author.full_name,
                "author_organization": str(m.author_organization)
                if m.author_organization_id
                else "StockLink",
                "created_at": m.created_at,
            }
            for m in inc.messages.select_related("author", "author_organization")
        ],
        "attachments": [
            {"id": str(a.id), "original_name": a.original_name, "size": a.size} for a in inc.attachments.all()
        ],
        "actions": [
            a
            for a, (src, _t) in services.INCIDENT_FLOW.items()
            if inc.status in src
            and (
                (a in ("review", "resolve") and side in (services.SELLER, services.ADMIN))
                or (a == "close" and side in (services.BUYER, services.ADMIN))
                or (a == "admin_close" and side == services.ADMIN)
            )
        ],
    }


class IncidentListView(OrgAPIView):
    @extend_schema(operation_id="incidents_list", responses={200: OpenApiResponse(description="Incidents")})
    def get(self, request):
        ctx = self.ctx
        if request.user.is_platform_admin and request.query_params.get("scope") == "platform":
            qs = Incident.objects.all()
        else:
            if not ctx.organization:
                raise forbidden()
            qs = Incident.objects.filter(Q(order__buyer=ctx.organization) | Q(order__seller=ctx.organization))
        if request.query_params.get("status"):
            qs = qs.filter(status__in=request.query_params["status"].split(","))
        qs = qs.select_related("order").order_by("-created_at", "id")
        return self.paginate(
            qs,
            lambda i: {
                **incident_summary(i),
                "order_reference": i.order.reference,
                "buyer_name": i.order.buyer_name,
                "seller_name": i.order.seller_name,
            },
        )


class IncidentDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Incident")})
    def get(self, request, incident_id):
        inc, side = services.scoped_incident(incident_id, self.ctx, request.user)
        if side == services.ADMIN:
            audit(request.user, "INCIDENT_VIEWED", inc, organization=inc.order.seller)
        return Response(incident_detail(inc, side))

    @extend_schema(request=None, responses={200: OpenApiResponse(description="Incident")})
    def post(self, request, incident_id):
        inc = services.incident_action(
            incident_id,
            self.ctx,
            request.user,
            request.data.get("action"),
            request.data.get("decision", ""),
            request.data.get("version"),
        )
        _, side = services.scoped_incident(inc.id, self.ctx, request.user)
        return Response(incident_detail(inc, side))


class IncidentMessagesView(OrgAPIView):
    @extend_schema(request=MessageSerializer, responses={201: OpenApiResponse(description="Message")})
    def post(self, request, incident_id):
        s = MessageSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.add_incident_message(incident_id, self.ctx, request.user, s.validated_data["body"])
        inc, side = services.scoped_incident(incident_id, self.ctx, request.user)
        return Response(incident_detail(inc, side), status=201)


class IncidentAttachmentsView(OrgAPIView):
    @extend_schema(request=None, responses={201: OpenApiResponse(description="Pièce jointe")})
    def post(self, request, incident_id):
        inc, side = services.scoped_incident(incident_id, self.ctx, request.user)
        if side not in (services.BUYER, services.SELLER):
            raise forbidden()
        f = request.FILES.get("file")
        if not f:
            raise invalid("FILE_REQUIRED", "Fichier manquant.")
        meta = validate_and_store(f, f"incidents/{inc.id}")
        a = IncidentAttachment.objects.create(incident=inc, uploaded_by=request.user, **meta)
        return Response({"id": str(a.id), "original_name": a.original_name}, status=201)


class IncidentAttachmentDownloadView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Fichier")})
    def get(self, request, incident_id, attachment_id):
        inc, side = services.scoped_incident(incident_id, self.ctx, request.user)
        a = IncidentAttachment.objects.filter(incident=inc, pk=attachment_id).first()
        if not a:
            raise not_found()
        if side == services.ADMIN:
            audit(request.user, "INCIDENT_ATTACHMENT_VIEWED", a, organization=inc.order.seller)
        return private_file_response(a.storage_name, a.content_type, a.original_name)


class OrderMessagesView(OrgAPIView):
    """Private thread per order. Admin access requires an incident on the order and is audited."""

    def _order(self, request, order_id):
        ctx = self.ctx
        if request.user.is_platform_admin and request.query_params.get("as") == "admin":
            order = Order.objects.filter(pk=order_id).first()
            if not order or not Incident.objects.filter(order=order).exists():
                raise not_found()
            audit(request.user, "ORDER_MESSAGES_VIEWED", order, organization=order.seller)
            return order, services.ADMIN
        order = services.scoped_order(order_id, ctx)
        side = services.side_of(order, ctx)
        if side == services.SELLER and not ctx.has("messages"):
            raise forbidden()
        if side == services.BUYER and not ctx.has("messages"):
            raise forbidden()
        return order, side

    @extend_schema(
        parameters=[OpenApiParameter("after", str)], responses={200: OpenApiResponse(description="Messages")}
    )
    def get(self, request, order_id):
        order, side = self._order(request, order_id)
        qs = (
            Message.objects.select_related("author", "author_organization")
            .filter(order=order)
            .order_by("-created_at", "-id")
        )
        page = self.paginate(
            qs,
            lambda m: {
                "id": str(m.id),
                "body": m.body,
                "author": m.author.full_name,
                "author_organization": str(m.author_organization),
                "mine": m.author_id == request.user.id,
                "created_at": m.created_at,
            },
        )
        if side != services.ADMIN:
            MessageReadState.objects.update_or_create(
                order=order, user=request.user, defaults={"last_read_at": timezone.now()}
            )
        return page

    @extend_schema(request=MessageSerializer, responses={201: OpenApiResponse(description="Message")})
    def post(self, request, order_id):
        from apps.messaging.models import enqueue

        order, side = self._order(request, order_id)
        if side == services.ADMIN:
            raise forbidden()
        s = MessageSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        body = s.validated_data["body"].strip()
        if not body:
            raise invalid("VALIDATION_ERROR", "Message vide.")
        m = Message.objects.create(
            order=order, author=request.user, author_organization=self.ctx.organization, body=body
        )
        enqueue(
            "ORDER_MESSAGE",
            f"order_message:{m.id}",
            order_id=str(order.id),
            author_org=str(self.ctx.organization.id),
        )
        MessageReadState.objects.update_or_create(
            order=order, user=request.user, defaults={"last_read_at": timezone.now()}
        )
        return Response(
            {"id": str(m.id), "body": m.body, "created_at": m.created_at, "mine": True}, status=201
        )


class AdminOrderInterventionView(AdminAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Commande")})
    def post(self, request, order_id):
        reason = request.data.get("reason", "")
        order = services.transition(
            order_id,
            "admin_delivery_failed",
            actor=request.user,
            reason=reason,
            version=request.data.get("version"),
        )
        return Response(order_summary(order, "ADMIN", True))


class AdminOrderListView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Commandes")})
    def get(self, request):
        qs = Order.objects.all().order_by("-submitted_at", "id")
        p = request.query_params
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("q"):
            qs = qs.filter(
                Q(reference__icontains=p["q"])
                | Q(buyer_name__icontains=p["q"])
                | Q(seller_name__icontains=p["q"])
            )
        return self.paginate(qs, lambda o: order_summary(o, "ADMIN", True))
