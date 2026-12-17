from django.urls import path

from apps.accounts import views as acc
from apps.catalog import import_views as imp
from apps.catalog import views as cat
from apps.checkout import views as chk
from apps.inventory import views as inv
from apps.messaging import views as msg
from apps.orders import views as ord_
from apps.organizations import admin_views as orgadm
from apps.organizations import views as org
from apps.pricing import views as promo
from apps.reporting import views as rep
from apps.subscriptions import views as sub

urlpatterns = [
    # Auth & context
    path("auth/csrf", acc.CsrfView.as_view()),
    path("auth/register", acc.RegisterView.as_view()),
    path("auth/login", acc.LoginView.as_view()),
    path("auth/logout", acc.LogoutView.as_view()),
    path("auth/verify-email", acc.VerifyEmailView.as_view()),
    path("auth/resend-verification", acc.ResendVerificationView.as_view()),
    path("auth/password-reset", acc.PasswordResetView.as_view()),
    path("auth/password-reset/confirm", acc.PasswordResetConfirmView.as_view()),
    path("auth/change-password", acc.ChangePasswordView.as_view()),
    path("auth/otp/setup", acc.OtpSetupView.as_view()),
    path("auth/otp/verify", acc.OtpVerifyView.as_view()),
    path("me", acc.MeView.as_view()),
    path("me/active-organization", acc.ActiveOrganizationView.as_view()),
    path("me/tutorial", acc.TutorialView.as_view()),
    # Reference data
    path("reference/governorates", org.GovernoratesView.as_view()),
    path("reference/categories", cat.CategoriesView.as_view()),
    path("plans", sub.PlansView.as_view()),
    # Organization
    path("organization", org.CurrentOrganizationView.as_view()),
    path("organization/submit", org.SubmitOrganizationView.as_view()),
    path("organization/shop", org.ShopSettingsView.as_view()),
    path("organization/documents", org.DocumentsView.as_view()),
    path("organization/documents/<uuid:doc_id>/download", org.DocumentDownloadView.as_view()),
    path("organization/members", org.MembersView.as_view()),
    path("organization/members/<int:membership_id>", org.MemberDetailView.as_view()),
    path("organization/members/<int:membership_id>/revoke", org.MemberRevokeView.as_view()),
    path("organization/transfer-ownership", org.TransferOwnershipView.as_view()),
    path("organization/invitations", org.InvitationsView.as_view()),
    path("organization/invitations/<uuid:invitation_id>/revoke", org.InvitationRevokeView.as_view()),
    path("organization/addresses", org.AddressesView.as_view()),
    path("organization/addresses/<uuid:address_id>", org.AddressDetailView.as_view()),
    path("invitations/lookup", org.InvitationLookupView.as_view()),
    path("invitations/accept", org.InvitationAcceptView.as_view()),
    # Buyer catalog
    path("offers", cat.OfferSearchView.as_view()),
    path("offers/<uuid:offer_id>", cat.OfferDetailView.as_view()),
    path("products/<uuid:product_id>/offers", cat.ProductComparisonView.as_view()),
    path("favorites", cat.FavoritesView.as_view()),
    path("favorites/<uuid:offer_id>", cat.FavoriteDetailView.as_view()),
    path("sellers", cat.SellersView.as_view()),
    path("sellers/<uuid:seller_id>/follow", cat.FollowSellerView.as_view()),
    path("buy/dashboard", rep.BuyerDashboardView.as_view()),
    # Cart & checkout
    path("cart", chk.CartView.as_view()),
    path("cart/lines/<uuid:offer_id>", chk.CartLineView.as_view()),
    path("checkout/quote", chk.QuoteView.as_view()),
    path("checkout/promo-preview", chk.PromoPreviewView.as_view()),
    path("checkout/confirm", chk.ConfirmView.as_view()),
    path("checkout/confirmations/<str:key>", chk.ConfirmationLookupView.as_view()),
    # Orders
    path("orders", ord_.OrderListView.as_view()),
    path("orders/<uuid:order_id>", ord_.OrderDetailView.as_view()),
    path("orders/<uuid:order_id>/transitions", ord_.OrderTransitionView.as_view()),
    path("orders/<uuid:order_id>/payments", ord_.OrderPaymentView.as_view()),
    path("orders/<uuid:order_id>/incidents", ord_.OrderIncidentsView.as_view()),
    path("orders/<uuid:order_id>/returns", ord_.OrderReturnsView.as_view()),
    path("orders/<uuid:order_id>/messages", ord_.OrderMessagesView.as_view()),
    path("orders/<uuid:order_id>/documents/<str:kind>", ord_.OrderDocumentView.as_view()),
    path("orders/<uuid:order_id>/reorder", ord_.ReorderView.as_view()),
    path("incidents", ord_.IncidentListView.as_view()),
    path("incidents/<uuid:incident_id>", ord_.IncidentDetailView.as_view()),
    path("incidents/<uuid:incident_id>/messages", ord_.IncidentMessagesView.as_view()),
    path("incidents/<uuid:incident_id>/attachments", ord_.IncidentAttachmentsView.as_view()),
    path(
        "incidents/<uuid:incident_id>/attachments/<uuid:attachment_id>",
        ord_.IncidentAttachmentDownloadView.as_view(),
    ),
    path("notifications", msg.NotificationsView.as_view()),
    path("notifications/read-all", msg.NotificationReadView.as_view()),
    path("notifications/<uuid:notification_id>/read", msg.NotificationReadView.as_view()),
    # Seller
    path("seller/dashboard", rep.SellerDashboardView.as_view()),
    path("seller/offers", cat.SellerOffersView.as_view()),
    path("seller/promo-codes", promo.SellerPromoCodesView.as_view()),
    path("seller/promo-codes/<uuid:promo_id>", promo.SellerPromoCodeDetailView.as_view()),
    path("seller/offers/export.csv", imp.OfferExportView.as_view()),
    path("seller/offers/<uuid:offer_id>", cat.SellerOfferDetailView.as_view()),
    path("seller/offers/<uuid:offer_id>/archive", cat.SellerOfferArchiveView.as_view()),
    path("seller/products", cat.ProductsView.as_view()),
    path("seller/imports", imp.ImportsView.as_view()),
    path("seller/imports/template.<str:fmt>", imp.ImportTemplateView.as_view()),
    path("seller/imports/<uuid:batch_id>", imp.ImportDetailView.as_view()),
    path("seller/imports/<uuid:batch_id>/confirm", imp.ImportConfirmView.as_view()),
    path("seller/imports/<uuid:batch_id>/errors.csv", imp.ImportErrorsFileView.as_view()),
    path("seller/inventory", inv.InventoryListView.as_view()),
    path("seller/inventory/reconcile", inv.ReconcileView.as_view()),
    path("seller/inventory/<uuid:offer_id>/adjustments", inv.AdjustmentView.as_view()),
    path("seller/inventory/<uuid:offer_id>/movements", inv.MovementsView.as_view()),
    path("seller/delivery-rules", org.DeliveryRulesView.as_view()),
    path("seller/delivery-rules/preview", org.DeliveryPreviewView.as_view()),
    path("seller/delivery-rules/<uuid:rule_id>", org.DeliveryRuleDetailView.as_view()),
    path("seller/subscription", sub.SellerSubscriptionView.as_view()),
    path("seller/plan-requests", sub.PlanRequestsView.as_view()),
    path("seller/plan-requests/<uuid:request_id>/cancel", sub.PlanRequestCancelView.as_view()),
    # Reports
    path("reports/metrics", rep.MetricsView.as_view()),
    path("reports/orders.csv", rep.OrdersExportView.as_view()),
    # Platform administration
    path("admin/dashboard", rep.AdminDashboardView.as_view()),
    path("admin/organizations", orgadm.AdminOrganizationsView.as_view()),
    path("admin/organizations/<uuid:org_id>", orgadm.AdminOrganizationDetailView.as_view()),
    path("admin/organizations/<uuid:org_id>/review", orgadm.AdminOrganizationReviewView.as_view()),
    path("admin/organizations/<uuid:org_id>/renew", sub.AdminRenewView.as_view()),
    path("admin/products", cat.AdminProductsView.as_view()),
    path("admin/products/<uuid:product_id>/review", cat.AdminProductReviewView.as_view()),
    path("admin/categories", cat.AdminCategoriesView.as_view()),
    path("admin/categories/<int:category_id>", cat.AdminCategoryDetailView.as_view()),
    path("admin/plans", sub.AdminPlansView.as_view()),
    path("admin/plans/<int:plan_id>", sub.AdminPlanDetailView.as_view()),
    path("admin/plan-requests", sub.AdminPlanRequestsView.as_view()),
    path("admin/plan-requests/<uuid:request_id>/decision", sub.AdminPlanRequestDecisionView.as_view()),
    path("admin/subscriptions", sub.AdminSubscriptionsView.as_view()),
    path("admin/orders", ord_.AdminOrderListView.as_view()),
    path("admin/orders/<uuid:order_id>/delivery-failed", ord_.AdminOrderInterventionView.as_view()),
    path("admin/audit-logs", orgadm.AdminAuditLogView.as_view()),
    path("admin/emails", msg.AdminEmailsView.as_view()),
]
