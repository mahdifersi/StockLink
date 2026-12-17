import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { createBrowserRouter, Link, Navigate, Outlet, RouterProvider, ScrollRestoration, useLocation } from "react-router-dom";

import { Alert, Spinner } from "@/components/ui";
import { AppShell, type NavItem } from "@/layouts/AppShell";
import { homePath, useSession } from "@/lib/session";
import { AccountPage } from "@/pages/account/Account";
import { BuyHomePage, FavoritesPage, SuppliersPage } from "@/pages/buy/BuyHome";
import { CartPage } from "@/pages/buy/Cart";
import { useCart } from "@/pages/buy/cartApi";
import { CatalogPage } from "@/pages/buy/Catalog";
import { CheckoutPage, CheckoutSuccessPage } from "@/pages/buy/Checkout";
import { ComparePage } from "@/pages/buy/Compare";
import { OfferDetailPage } from "@/pages/buy/OfferDetail";
import { IncidentDetailPage, IncidentsPage } from "@/pages/orders/Incidents";
import { OrderDetailPage, OrdersPage } from "@/pages/orders/Orders";
import { AdminOtpPage } from "@/pages/platform/AdminOtp";
import { AdminOrdersPage, AuditPage, CategoriesPage, EmailsPage, PlansAdminPage, PlatformHomePage, ProductsReviewPage, ReviewDetailPage, ReviewsPage } from "@/pages/platform/Platform";
import { ForgotPasswordPage, InvitationPage, LoginPage, RegisterPage, ResetPasswordPage, VerifyEmailPage } from "@/pages/public/Auth";
import { HelpPage, Home, HowItWorks, PricingPage } from "@/pages/public/Home";
import { OnboardingPage } from "@/pages/public/Onboarding";
import { PublicLayout } from "@/pages/public/PublicLayout";
import { ImportPage } from "@/pages/sell/Import";
import { OfferEditorPage, SellerOffersPage } from "@/pages/sell/Offers";
import { PlanPage } from "@/pages/sell/Plan";
import { PromoCodesPage } from "@/pages/sell/Promos";
import { SellHomePage } from "@/pages/sell/SellHome";
import { DeliverySettingsPage, ShopSettingsPage } from "@/pages/sell/Settings";
import { StockPage } from "@/pages/sell/Stock";

/** Polls readiness; shows a clear message when the API or the database is down (503). */
function HealthBanner() {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const r = await fetch("/api/v1/health/ready", { credentials: "same-origin", cache: "no-store" });
      await r.text(); // always consume the body: an unread response keeps the request (and connection) open
      if (!r.ok) throw new Error(String(r.status));
      return true;
    },
    refetchInterval: (query) => (query.state.status === "error" ? 10_000 : 60_000),
    retry: false,
  });
  if (!q.isError) return null;
  return <div className="fixed inset-x-0 top-0 z-50 p-2"><Alert tone="danger" title={t("errors.unavailable_title")}>{t("errors.unavailable")}</Alert></div>;
}

function Loading() {
  const { t } = useTranslation();
  return <div className="flex min-h-screen items-center justify-center"><Spinner label={t("common.loading")} /></div>;
}

function Root() {
  return (<><HealthBanner /><ScrollRestoration /><Outlet /></>);
}

/** Route guard: authentication, workspace kind and approval are re-checked by the API on every call. */
function Guard({ need, children }: { need: "auth" | "buyer" | "seller" | "admin" | "approved"; children: ReactNode }) {
  const { me, loading, org } = useSession();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!me?.authenticated) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (need === "admin" && !me.user?.is_platform_admin) return <Navigate to={homePath(me)} replace />;
  if (need === "admin" && me.user?.otp?.required && !me.user.otp.verified) return <main id="main" className="p-4"><AdminOtpPage /></main>;
  if (need === "buyer" && (org?.kind !== "RETAILER" || !["APPROVED", "SUSPENDED"].includes(org.status))) return <Navigate to={homePath(me)} replace />;
  if (need === "seller" && (org?.kind !== "WHOLESALER" || !["APPROVED", "SUSPENDED"].includes(org.status))) return <Navigate to={homePath(me)} replace />;
  return <>{children}</>;
}

function BuyerShell() {
  const { t } = useTranslation();
  const cart = useCart();
  const nav: NavItem[] = [
    { to: "/buy", label: t("nav.home"), icon: "🏠", end: true },
    { to: "/buy/catalog", label: t("nav.catalog"), icon: "🔎" },
    { to: "/buy/cart", label: t("nav.cart"), icon: "🛒", badge: cart.data?.line_count },
    { to: "/buy/orders", label: t("nav.orders"), icon: "📦" },
    { to: "/buy/account", label: t("nav.account"), icon: "👤" },
  ];
  return <AppShell nav={nav} tour="RETAILER" />;
}

function SellerShell() {
  const { t } = useTranslation();
  const { can } = useSession();
  const nav: NavItem[] = [
    { to: "/sell", label: t("nav.home"), icon: "🏠", end: true },
    { to: "/sell/orders", label: t("nav.orders"), icon: "📦" },
    ...(can("catalog.view") ? [{ to: "/sell/offers", label: t("nav.offers"), icon: "🏷️" }] : []),
    { to: "/sell/stock", label: t("nav.stock"), icon: "📊" },
    { to: "/sell/settings", label: t("nav.settings"), icon: "⚙️" },
  ];
  return <AppShell nav={nav} tour="WHOLESALER" />;
}

function PlatformShell() {
  const { t } = useTranslation();
  const nav: NavItem[] = [
    { to: "/platform", label: t("nav.home"), icon: "🏠", end: true },
    { to: "/platform/reviews", label: t("nav.reviews"), icon: "✅" },
    { to: "/platform/products", label: t("nav.products"), icon: "🏷️" },
    { to: "/platform/incidents", label: t("nav.incidents"), icon: "⚠️" },
    { to: "/platform/plans", label: t("nav.plans"), icon: "💳" },
    { to: "/platform/more", label: t("nav.more"), icon: "☰" },
  ];
  return <AppShell nav={nav} tour="PLATFORM" />;
}

function PlatformMore() {
  const { t } = useTranslation();
  const links: [string, string][] = [["/platform/orders", t("platform.orders")], ["/platform/categories", t("platform.categories")], ["/platform/audit", t("platform.audit")], ["/platform/emails", t("platform.emails")]];
  return <ul className="mx-auto flex max-w-md flex-col gap-2">{links.map(([to, label]) => <li key={to}><Link className="block rounded-xl border border-navy-100 bg-white p-3 font-semibold" to={to}>{label}</Link></li>)}</ul>;
}

function SellerSettings() {
  const { t } = useTranslation();
  const { can } = useSession();
  return (
    <div className="flex flex-col gap-4">
      {can("shop.manage") ? <ShopSettingsPage /> : <Alert tone="info">{t("shop.owner_only")}</Alert>}
      <ul className="mx-auto flex w-full max-w-3xl flex-wrap gap-2 text-sm font-semibold">
        <li><Link className="inline-block rounded-lg border border-navy-100 bg-white px-3 py-2" to="/sell/settings/delivery">{t("delivery.title")}</Link></li>
        {can("subscription.manage") && <li><Link className="inline-block rounded-lg border border-navy-100 bg-white px-3 py-2" to="/sell/plan">{t("plan.title")}</Link></li>}
        {can("prices.edit") && <li><Link className="inline-block rounded-lg border border-navy-100 bg-white px-3 py-2" to="/sell/promos">{t("promo.title")}</Link></li>}
        <li><Link className="inline-block rounded-lg border border-navy-100 bg-white px-3 py-2" to="/sell/incidents">{t("incidents.title")}</Link></li>
        <li><Link className="inline-block rounded-lg border border-navy-100 bg-white px-3 py-2" to="/sell/account">{t("account.title")}</Link></li>
      </ul>
    </div>
  );
}

function NotFound() {
  const { t } = useTranslation();
  const { me } = useSession();
  return <div className="mx-auto max-w-md p-8 text-center"><h1 className="mb-2 text-xl font-bold">{t("errors.not_found_title")}</h1><p className="mb-4 text-sm">{t("errors.not_found")}</p><Link className="font-semibold text-petrol underline" to={homePath(me)}>{t("nav.home")}</Link></div>;
}

const router = createBrowserRouter([
  {
    element: <Root />,
    children: [
      {
        element: <PublicLayout />,
        children: [
          { path: "/", element: <Home /> },
          { path: "/how-it-works", element: <HowItWorks /> },
          { path: "/pricing", element: <PricingPage /> },
          { path: "/help", element: <HelpPage /> },
          { path: "/login", element: <LoginPage /> },
          { path: "/register", element: <RegisterPage /> },
          { path: "/verify-email", element: <VerifyEmailPage /> },
          { path: "/forgot-password", element: <ForgotPasswordPage /> },
          { path: "/reset-password", element: <ResetPasswordPage /> },
          { path: "/invitation", element: <InvitationPage /> },
          { path: "/onboarding", element: <Guard need="auth"><OnboardingPage /></Guard> },
        ],
      },
      {
        path: "/buy",
        element: <Guard need="buyer"><BuyerShell /></Guard>,
        children: [
          { index: true, element: <BuyHomePage /> },
          { path: "catalog", element: <CatalogPage /> },
          { path: "offers/:id", element: <OfferDetailPage /> },
          { path: "compare/:productId", element: <ComparePage /> },
          { path: "favorites", element: <FavoritesPage /> },
          { path: "suppliers", element: <SuppliersPage /> },
          { path: "cart", element: <CartPage /> },
          { path: "checkout", element: <CheckoutPage /> },
          { path: "checkout/success", element: <CheckoutSuccessPage /> },
          { path: "orders", element: <OrdersPage side="buy" /> },
          { path: "orders/:id", element: <OrderDetailPage side="buy" /> },
          { path: "incidents", element: <IncidentsPage scope="buy" /> },
          { path: "incidents/:id", element: <IncidentDetailPage scope="buy" /> },
          { path: "account", element: <AccountPage /> },
        ],
      },
      {
        path: "/sell",
        element: <Guard need="seller"><SellerShell /></Guard>,
        children: [
          { index: true, element: <SellHomePage /> },
          { path: "orders", element: <OrdersPage side="sell" /> },
          { path: "orders/:id", element: <OrderDetailPage side="sell" /> },
          { path: "offers", element: <SellerOffersPage /> },
          { path: "offers/new", element: <OfferEditorPage /> },
          { path: "offers/import", element: <ImportPage /> },
          { path: "offers/:id", element: <OfferEditorPage /> },
          { path: "stock", element: <StockPage /> },
          { path: "settings", element: <SellerSettings /> },
          { path: "settings/delivery", element: <DeliverySettingsPage /> },
          { path: "plan", element: <PlanPage /> },
          { path: "promos", element: <PromoCodesPage /> },
          { path: "incidents", element: <IncidentsPage scope="sell" /> },
          { path: "incidents/:id", element: <IncidentDetailPage scope="sell" /> },
          { path: "account", element: <AccountPage /> },
        ],
      },
      {
        path: "/platform",
        element: <Guard need="admin"><PlatformShell /></Guard>,
        children: [
          { index: true, element: <PlatformHomePage /> },
          { path: "reviews", element: <ReviewsPage /> },
          { path: "reviews/:id", element: <ReviewDetailPage /> },
          { path: "products", element: <ProductsReviewPage /> },
          { path: "incidents", element: <IncidentsPage scope="platform" /> },
          { path: "incidents/:id", element: <IncidentDetailPage scope="platform" /> },
          { path: "plans", element: <PlansAdminPage /> },
          { path: "orders", element: <AdminOrdersPage /> },
          { path: "categories", element: <CategoriesPage /> },
          { path: "audit", element: <AuditPage /> },
          { path: "emails", element: <EmailsPage /> },
          { path: "more", element: <PlatformMore /> },
        ],
      },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
