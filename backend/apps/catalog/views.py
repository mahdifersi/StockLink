from django.db import IntegrityError, transaction
from django.db.models import F, Prefetch, Q
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog import services
from apps.catalog.models import Category, Favorite, FollowedSeller, PriceTier, Product, SellerOffer
from apps.catalog.serializers import (
    CategorySerializer,
    OfferCreateSerializer,
    OfferUpdateSerializer,
    ProductSubmitSerializer,
    offer_data,
    product_data,
    terms_of,
)
from apps.common.errors import invalid, not_found
from apps.common.views import AdminAPIView, OrgAPIView
from apps.organizations.models import Address, DeliveryRule, Organization
from apps.pricing.delivery import resolve_delivery
from apps.pricing.engine import group_totals, propose_for_need

OFFER_SORTS = {
    "price_asc": ["base_price_millimes", "id"],
    "price_desc": ["-base_price_millimes", "id"],
    "name": ["product__name_fr", "id"],
    "newest": ["-created_at", "id"],
}


def offers_queryset(qs):
    return qs.select_related("product__brand", "product__category", "seller", "balance").prefetch_related(
        Prefetch("tiers", queryset=PriceTier.objects.order_by("min_qty"))
    )


class CategoriesView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: CategorySerializer(many=True)})
    def get(self, request):
        return Response(
            CategorySerializer(
                Category.objects.filter(is_active=True).select_related("parent"), many=True
            ).data
        )


def buyer_context(view):
    ctx = view.ctx
    ctx.require_buyer("buy.view")
    ctx.require_approved()
    return ctx


def search_filters(qs, params):
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(product__name_fr__icontains=q)
            | Q(product__name_ar__icontains=q)
            | Q(product__brand__name__icontains=q)
            | Q(sku__icontains=q)
            | Q(product__gtin=q)
        )
    if params.get("category"):
        codes = params.get("category").split(",")
        qs = qs.filter(Q(product__category__code__in=codes) | Q(product__category__parent__code__in=codes))
    if params.get("seller"):
        qs = qs.filter(seller_id=params.get("seller"))
    if params.get("product"):
        qs = qs.filter(product_id=params.get("product"))
    if params.get("available") in ("1", "true"):
        qs = qs.filter(balance__physical_qty__gte=F("balance__reserved_qty") + F("min_qty"))
    if params.get("pieces_per_unit"):
        try:
            qs = qs.filter(pieces_per_unit=int(params["pieces_per_unit"]))
        except ValueError:
            raise invalid("VALIDATION_ERROR", "Conditionnement invalide.")
    for key, lookup in (("price_min", "base_price_millimes__gte"), ("price_max", "base_price_millimes__lte")):
        if params.get(key):
            try:
                qs = qs.filter(**{lookup: int(params[key])})
            except ValueError:
                raise invalid("VALIDATION_ERROR", "Prix invalide.")
    if params.get("governorate"):
        delivers = services.delivers_to_filter(params["governorate"], params.get("city", ""))
        if params.get("include_pickup") in ("1", "true"):
            qs = qs.filter(delivers | Q(seller__pickup_enabled=True))
        else:
            qs = qs.filter(delivers)
    return qs


class OfferSearchView(OrgAPIView):
    @extend_schema(
        operation_id="offers_list",
        parameters=[
            OpenApiParameter("q", str),
            OpenApiParameter("category", str),
            OpenApiParameter("seller", str),
            OpenApiParameter("available", str),
            OpenApiParameter("governorate", str),
            OpenApiParameter("city", str),
            OpenApiParameter("price_min", int),
            OpenApiParameter("price_max", int),
            OpenApiParameter("pieces_per_unit", int),
            OpenApiParameter("sort", str),
            OpenApiParameter("page", int),
        ],
        responses={200: OpenApiResponse(description="Offres paginées")},
    )
    def get(self, request):
        ctx = buyer_context(self)
        qs = search_filters(services.visible_offers(), request.query_params)
        sort = OFFER_SORTS.get(request.query_params.get("sort", "name"), OFFER_SORTS["name"])
        qs = offers_queryset(qs.order_by(*sort))
        fav_ids = set(
            Favorite.objects.filter(user=request.user, organization=ctx.organization).values_list(
                "offer_id", flat=True
            )
        )
        return self.paginate(qs, lambda o: {**offer_data(o), "is_favorite": o.id in fav_ids})


class OfferDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Offre")})
    def get(self, request, offer_id):
        ctx = buyer_context(self)
        offer = offers_queryset(services.visible_offers()).filter(pk=offer_id).first()
        if not offer:
            raise not_found()
        data = offer_data(offer)
        seller = offer.seller
        data["seller"].update(
            {
                "pickup_enabled": seller.pickup_enabled,
                "pickup_address": seller.pickup_address if seller.pickup_enabled else "",
                "min_order_millimes": seller.min_order_millimes,
                "opening_hours": seller.opening_hours,
                "governorate": seller.governorate,
                "city": seller.city,
            }
        )
        data["is_favorite"] = Favorite.objects.filter(
            user=request.user, organization=ctx.organization, offer=offer
        ).exists()
        data["comparable_count"] = (
            services.visible_offers().filter(product=offer.product).exclude(pk=offer.pk).count()
        )
        address = _address(ctx, request.query_params.get("address_id"))
        if address:
            terms, error = resolve_delivery(seller, "DELIVERY", address.governorate, address.city)
            data["delivery"] = (
                {
                    "available": True,
                    "fee_millimes": terms.fee_millimes,
                    "min_order_millimes": terms.min_order_millimes,
                    "free_threshold_millimes": terms.free_threshold_millimes,
                    "lead_time_days": terms.lead_time_days,
                }
                if terms
                else {"available": False, "error": error}
            )
        return Response(data)


def _address(ctx, address_id):
    if not address_id:
        return Address.objects.filter(
            organization=ctx.organization, archived_at__isnull=True, is_default=True
        ).first()
    addr = Address.objects.filter(
        organization=ctx.organization, pk=address_id, archived_at__isnull=True
    ).first()
    if not addr:
        raise not_found("Adresse introuvable.")
    return addr


class ProductComparisonView(OrgAPIView):
    """Compare offers of the same variant for a real need in pieces."""

    @extend_schema(
        parameters=[
            OpenApiParameter("need_pieces", int),
            OpenApiParameter("address_id", str),
            OpenApiParameter("method", str),
        ],
        responses={200: OpenApiResponse(description="Comparaison")},
    )
    def get(self, request, product_id):
        from apps.checkout.services import cart_seller_subtotals

        ctx = buyer_context(self)
        product = (
            Product.objects.select_related("brand", "category")
            .filter(pk=product_id, status=Product.Status.APPROVED)
            .first()
        )
        if not product:
            raise not_found()
        need = request.query_params.get("need_pieces")
        try:
            need = int(need) if need not in (None, "") else None
        except ValueError:
            raise invalid("VALIDATION_ERROR", "Besoin invalide.", {"fields": {"need_pieces": ["INTEGER"]}})
        if need is not None and (need < 1 or need > 1_000_000):
            raise invalid("VALIDATION_ERROR", "Besoin invalide.", {"fields": {"need_pieces": ["RANGE"]}})
        method = request.query_params.get("method") or None
        address = _address(ctx, request.query_params.get("address_id")) if method != "PICKUP" else None
        offers = list(
            offers_queryset(services.visible_offers().filter(product=product)).order_by(
                "base_price_millimes", "id"
            )
        )
        cart_subtotals = cart_seller_subtotals(request.user, ctx.organization)
        rules = list(DeliveryRule.objects.filter(seller_id__in={o.seller_id for o in offers}, is_active=True))
        rows = []
        for o in offers:
            row = offer_data(o)
            terms = terms_of(o)
            row["proposal"] = None
            goods = None
            if need:
                p = propose_for_need(terms, need)
                row["proposal"] = p.__dict__
                goods = p.goods_millimes
                row["available_for_need"] = (
                    o.balance.available_qty >= p.lots if hasattr(o, "balance") else False
                )
            else:
                row["available_for_need"] = row["in_stock"]
            seller_rules = [r for r in rules if r.seller_id == o.seller_id]
            delivery = None
            if method == "PICKUP" or (method is None and not address):
                dterms, derr = (
                    resolve_delivery(o.seller, "PICKUP")
                    if method == "PICKUP"
                    else (None, "DESTINATION_UNKNOWN")
                )
            else:
                dterms, derr = resolve_delivery(
                    o.seller,
                    "DELIVERY",
                    address.governorate if address else None,
                    address.city if address else "",
                    rules=seller_rules,
                )
            if dterms and goods is not None:
                other = cart_subtotals.get(str(o.seller_id), 0)
                totals = group_totals(goods + other, dterms)
                delivery = {
                    "available": True,
                    "method": dterms.method,
                    "fee_millimes": totals.fee_millimes,
                    "missing_for_minimum_millimes": totals.missing_millimes,
                    "lead_time_days": dterms.lead_time_days,
                    "cart_subtotal_millimes": other,
                }
            elif dterms:
                delivery = {
                    "available": True,
                    "method": dterms.method,
                    "fee_millimes": dterms.fee_millimes,
                    "min_order_millimes": dterms.min_order_millimes,
                    "lead_time_days": dterms.lead_time_days,
                }
            else:
                delivery = {"available": False, "error": derr}
            row["delivery"] = delivery
            row["pickup_enabled"] = o.seller.pickup_enabled
            rows.append(row)
        eligible = [
            r
            for r in rows
            if r["available_for_need"]
            and (r["delivery"]["available"] or r["delivery"].get("error") == "DESTINATION_UNKNOWN")
        ]
        best = {}
        if eligible:
            best["per_piece"] = min(
                eligible,
                key=lambda r: (
                    r["proposal"]["per_piece_millimes"] if r["proposal"] else r["per_piece_millimes"],
                    r["id"],
                ),
            )["id"]
            if need:
                best["goods_amount"] = min(
                    eligible, key=lambda r: (r["proposal"]["goods_millimes"], r["id"])
                )["id"]
                destination_known = method == "PICKUP" or address is not None
                if destination_known:
                    with_fees = [r for r in eligible if r["delivery"]["available"]]
                    if with_fees:
                        best["total_with_fees"] = min(
                            with_fees,
                            key=lambda r: (
                                r["proposal"]["goods_millimes"] + r["delivery"]["fee_millimes"],
                                r["id"],
                            ),
                        )["id"]
        return Response(
            {
                "product": product_data(product),
                "need_pieces": need,
                "address": {
                    "id": str(address.id),
                    "label": address.label,
                    "governorate": address.governorate,
                    "city": address.city,
                }
                if address
                else None,
                "method": method,
                "offers": rows,
                "best": best,
            }
        )


class FavoritesView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Favoris")})
    def get(self, request):
        ctx = buyer_context(self)
        ids = Favorite.objects.filter(user=request.user, organization=ctx.organization).values_list(
            "offer_id", flat=True
        )
        offers = offers_queryset(SellerOffer.objects.filter(id__in=ids)).order_by("product__name_fr")
        visible = set(services.visible_offers().filter(id__in=ids).values_list("id", flat=True))
        return Response(
            [{**offer_data(o), "is_favorite": True, "unavailable": o.id not in visible} for o in offers]
        )

    @extend_schema(request=None, responses={201: None})
    def post(self, request):
        ctx = buyer_context(self)
        offer = services.visible_offers().filter(pk=request.data.get("offer_id")).first()
        if not offer:
            raise not_found()
        try:
            with transaction.atomic():
                Favorite.objects.get_or_create(user=request.user, organization=ctx.organization, offer=offer)
        except IntegrityError:
            pass
        return Response({"offer_id": str(offer.id), "is_favorite": True}, status=201)


class FavoriteDetailView(OrgAPIView):
    @extend_schema(responses={204: None})
    def delete(self, request, offer_id):
        ctx = buyer_context(self)
        Favorite.objects.filter(user=request.user, organization=ctx.organization, offer_id=offer_id).delete()
        return Response(status=204)


class SellersView(OrgAPIView):
    """Sellers visible to the buyer, with whether they serve the given address and follow state."""

    @extend_schema(responses={200: OpenApiResponse(description="Fournisseurs")})
    def get(self, request):
        from apps.subscriptions.services import active_seller_ids_subquery

        ctx = buyer_context(self)
        sellers = Organization.objects.filter(
            kind="WHOLESALER", status="APPROVED", id__in=active_seller_ids_subquery()
        ).order_by("display_name")
        address = _address(ctx, request.query_params.get("address_id"))
        followed = set(
            FollowedSeller.objects.filter(user=request.user, organization=ctx.organization).values_list(
                "seller_id", flat=True
            )
        )
        rules = list(DeliveryRule.objects.filter(seller__in=sellers, is_active=True))
        out = []
        for s in sellers:
            terms = None
            if address:
                terms, _ = resolve_delivery(
                    s,
                    "DELIVERY",
                    address.governorate,
                    address.city,
                    rules=[r for r in rules if r.seller_id == s.id],
                )
            if request.query_params.get("serves") in ("1", "true") and not (terms or s.pickup_enabled):
                continue
            out.append(
                {
                    "id": str(s.id),
                    "name": str(s),
                    "governorate": s.governorate,
                    "city": s.city,
                    "pickup_enabled": s.pickup_enabled,
                    "min_order_millimes": s.min_order_millimes,
                    "delivers_to_address": terms is not None,
                    "delivery_fee_millimes": terms.fee_millimes if terms else None,
                    "lead_time_days": terms.lead_time_days if terms else None,
                    "followed": s.id in followed,
                }
            )
        return Response(out)


class FollowSellerView(OrgAPIView):
    @extend_schema(request=None, responses={201: None})
    def post(self, request, seller_id):
        ctx = buyer_context(self)
        seller = Organization.objects.filter(pk=seller_id, kind="WHOLESALER", status="APPROVED").first()
        if not seller:
            raise not_found()
        FollowedSeller.objects.get_or_create(user=request.user, organization=ctx.organization, seller=seller)
        return Response({"followed": True}, status=201)

    @extend_schema(responses={204: None})
    def delete(self, request, seller_id):
        ctx = buyer_context(self)
        FollowedSeller.objects.filter(
            user=request.user, organization=ctx.organization, seller_id=seller_id
        ).delete()
        return Response(status=204)


# ---------------- Seller side ----------------


def seller_ctx(view, perm="catalog.view"):
    ctx = view.ctx
    ctx.require_seller(perm)
    ctx.require_can_operate()
    return ctx


class SellerOffersView(OrgAPIView):
    @extend_schema(
        operation_id="seller_offers_list", responses={200: OpenApiResponse(description="Offres du vendeur")}
    )
    def get(self, request):
        ctx = seller_ctx(self)
        qs = SellerOffer.objects.filter(seller=ctx.organization)
        p = request.query_params
        status = p.get("status", "active")
        if status == "active":
            qs = qs.filter(archived_at__isnull=True)
        elif status == "archived":
            qs = qs.filter(archived_at__isnull=False)
        elif status == "published":
            qs = qs.filter(archived_at__isnull=True, is_published=True)
        elif status == "unpublished":
            qs = qs.filter(archived_at__isnull=True, is_published=False)
        elif status == "low_stock":
            qs = qs.filter(
                archived_at__isnull=True,
                low_stock_threshold__gt=0,
                balance__physical_qty__lte=F("balance__reserved_qty") + F("low_stock_threshold"),
            )
        if p.get("q"):
            q = p["q"].strip()
            qs = qs.filter(
                Q(sku__icontains=q)
                | Q(product__name_fr__icontains=q)
                | Q(product__gtin=q)
                | Q(product__brand__name__icontains=q)
            )
        if p.get("category"):
            qs = qs.filter(product__category__code=p["category"])
        if p.get("product_status"):
            qs = qs.filter(product__status=p["product_status"])
        qs = offers_queryset(qs.order_by("product__name_fr", "sku", "id"))
        show = ctx.has("amounts.view")
        return self.paginate(qs, lambda o: offer_data(o, show_amounts=show, seller_view=True))

    @extend_schema(request=OfferCreateSerializer, responses={201: OpenApiResponse(description="Offre créée")})
    def post(self, request):
        ctx = seller_ctx(self, "catalog.edit")
        ctx.require("prices.edit")
        ctx.require_approved()
        s = OfferCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        offer = services.create_offer(seller=ctx.organization, actor=request.user, data=s.validated_data)
        offer = offers_queryset(SellerOffer.objects.filter(pk=offer.pk)).get()
        return Response(offer_data(offer, seller_view=True), status=201)


class SellerOfferDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Offre")})
    def get(self, request, offer_id):
        ctx = seller_ctx(self)
        offer = offers_queryset(SellerOffer.objects.filter(seller=ctx.organization, pk=offer_id)).first()
        if not offer:
            raise not_found()
        return Response(
            {
                **offer_data(offer, show_amounts=ctx.has("amounts.view"), seller_view=True),
                "has_history": services.has_history(offer),
            }
        )

    @extend_schema(request=OfferUpdateSerializer, responses={200: OpenApiResponse(description="Offre")})
    def patch(self, request, offer_id):
        ctx = seller_ctx(self, "catalog.edit")
        s = OfferUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        if data.get("is_published"):
            ctx.require_approved()
        services.update_offer(
            offer_id=offer_id, seller=ctx.organization, actor=request.user, ctx=ctx, data=data
        )
        offer = offers_queryset(SellerOffer.objects.filter(pk=offer_id)).get()
        return Response(offer_data(offer, seller_view=True))


class SellerOfferArchiveView(OrgAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Offre archivée")})
    def post(self, request, offer_id):
        ctx = seller_ctx(self, "catalog.edit")
        services.archive_offer(offer_id=offer_id, seller=ctx.organization, actor=request.user)
        offer = offers_queryset(SellerOffer.objects.filter(pk=offer_id)).get()
        return Response(offer_data(offer, seller_view=True))


class ProductsView(OrgAPIView):
    """Reference products a seller can attach an offer to (approved + own pending submissions)."""

    @extend_schema(responses={200: OpenApiResponse(description="Produits")})
    def get(self, request):
        ctx = seller_ctx(self)
        qs = Product.objects.select_related("brand", "category").filter(
            Q(status=Product.Status.APPROVED)
            | Q(status=Product.Status.PENDING, submitted_by=ctx.organization)
        )
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name_fr__icontains=q) | Q(brand__name__icontains=q) | Q(gtin=q))
        return self.paginate(qs.order_by("name_fr", "id"), product_data)

    @extend_schema(
        request=ProductSubmitSerializer, responses={201: OpenApiResponse(description="Référence soumise")}
    )
    def post(self, request):
        ctx = seller_ctx(self, "catalog.edit")
        ctx.require_approved()
        s = ProductSubmitSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        p = services.submit_product(seller=ctx.organization, actor=request.user, data=s.validated_data)
        return Response(product_data(p), status=201)


# ---------------- Platform admin ----------------


class AdminProductsView(AdminAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Références")})
    def get(self, request):
        qs = Product.objects.select_related("brand", "category", "submitted_by")
        status = request.query_params.get("status", "PENDING")
        if status:
            qs = qs.filter(status=status)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name_fr__icontains=q) | Q(gtin=q) | Q(brand__name__icontains=q))

        def ser(p):
            d = product_data(p)
            d["submitted_by"] = str(p.submitted_by) if p.submitted_by_id else None
            d["created_at"] = p.created_at
            d["review_note"] = p.review_note
            d["possible_duplicates"] = (
                [
                    {"id": str(x.id), "name_fr": x.name_fr, "variant": x.variant, "gtin": x.gtin}
                    for x in Product.objects.filter(status=Product.Status.APPROVED)
                    .filter(Q(gtin=p.gtin) if p.gtin else Q(name_fr__iexact=p.name_fr))
                    .exclude(pk=p.pk)[:5]
                ]
                if p.status == Product.Status.PENDING
                else []
            )
            return d

        return self.paginate(qs.order_by("created_at", "id"), ser)


class AdminProductReviewView(AdminAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Référence")})
    def post(self, request, product_id):
        p = services.review_product(
            product_id=product_id,
            admin=request.user,
            decision=request.data.get("decision"),
            note=request.data.get("note", ""),
            merge_into=request.data.get("merge_into"),
        )
        return Response(product_data(p))


class AdminCategoriesView(AdminAPIView):
    @extend_schema(responses={200: CategorySerializer(many=True)})
    def get(self, request):
        return Response(CategorySerializer(Category.objects.select_related("parent"), many=True).data)

    @extend_schema(request=CategorySerializer, responses={201: CategorySerializer})
    def post(self, request):
        from apps.audit.models import audit

        s = CategorySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        parent = (
            Category.objects.filter(code=request.data.get("parent")).first()
            if request.data.get("parent")
            else None
        )
        try:
            cat = Category.objects.create(parent=parent, **s.validated_data)
        except IntegrityError:
            raise invalid("CODE_TAKEN", "Code déjà utilisé.")
        audit(request.user, "CATEGORY_CREATED", cat)
        return Response(CategorySerializer(cat).data, status=201)


class AdminCategoryDetailView(AdminAPIView):
    @extend_schema(request=CategorySerializer, responses={200: CategorySerializer})
    def patch(self, request, category_id):
        from apps.audit.models import audit

        cat = Category.objects.filter(pk=category_id).first()
        if not cat:
            raise not_found()
        s = CategorySerializer(cat, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit(request.user, "CATEGORY_UPDATED", cat, fields=sorted(s.validated_data))
        return Response(CategorySerializer(cat).data)
