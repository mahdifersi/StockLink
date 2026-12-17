import { useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import type { Notification, Page } from "@/api/types";
import { ProductTour, replayTour, type TourKey } from "@/components/ProductTour";
import { Alert, Button, cx, Select } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { homePath, useSession } from "@/lib/session";

export function Logo() {
  return (
    <span className="inline-flex items-center gap-2 font-bold text-navy">
      <svg aria-hidden width="28" height="28" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#102A43" /><path d="M8 20l6-8 4 5 3-4 3 7" stroke="#4DB6AC" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
      StockLink
    </span>
  );
}

export function LanguageToggle() {
  const { i18n, t } = useTranslation();
  const other = i18n.language === "ar" ? "fr" : "ar";
  return (
    <button type="button" onClick={() => void i18n.changeLanguage(other)} lang={other}
      className="min-h-touch rounded-lg px-3 text-sm font-semibold text-navy hover:bg-navy-100" aria-label={t("common.switch_language")}>
      {other === "ar" ? "العربية" : "Français"}
    </button>
  );
}

function OrgSwitcher() {
  const { me, org, switchOrganization } = useSession();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const memberships = me?.memberships ?? [];
  if (!org || memberships.length < 2) return org ? <span className="hidden truncate text-sm font-semibold text-navy sm:inline">{org.display_name}</span> : null;
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="sr-only">{t("nav.active_org")}</span>
      <Select value={org.id} className="max-w-[12rem]" onChange={async (e) => {
        await switchOrganization(e.target.value);
        navigate("/", { replace: true });
      }}>
        {memberships.map((m) => <option key={m.id} value={m.id}>{m.display_name || m.legal_name || t("common.unnamed")}</option>)}
      </Select>
    </label>
  );
}

function NotificationBell() {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const q = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api.get<Page<Notification> & { unread: number }>("/api/v1/notifications", {}, { page_size: 10 }),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  });
  const unread = q.data?.unread ?? 0;
  return (
    <div className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="min-h-touch rounded-lg px-3 text-sm font-semibold text-navy hover:bg-navy-100">
        <span aria-hidden>🔔</span> {t("nav.notifications")}
        {unread > 0 && <span className="ms-1 rounded-full bg-danger px-1.5 text-xs text-white tabular-nums">{unread}</span>}
      </button>
      {open && (
        <div className="absolute end-0 z-30 mt-1 w-80 max-w-[90vw] rounded-xl border border-navy-100 bg-white p-2 shadow-lg">
          {(q.data?.results ?? []).length === 0 && <p className="p-3 text-sm text-navy-500">{t("notifications.empty")}</p>}
          <ul className="flex flex-col">
            {(q.data?.results ?? []).map((n) => (
              <li key={n.id}>
                <Link to={n.link || "#"} onClick={() => { setOpen(false); void api.post("/api/v1/notifications/{notification_id}/read", undefined, { notification_id: n.id }).then(() => q.refetch()); }}
                  className={cx("block rounded-lg p-2 text-sm hover:bg-canvas", !n.read && "font-semibold")}>
                  {!n.read && <span className="sr-only">{t("notifications.unread")} </span>}
                  {n.title}
                  <span className="block text-xs font-normal text-navy-500">{formatDate(n.created_at, i18n.language)}</span>
                </Link>
              </li>
            ))}
          </ul>
          {unread > 0 && <Button variant="ghost" block onClick={() => api.post("/api/v1/notifications/read-all").then(() => q.refetch())}>{t("notifications.mark_all")}</Button>}
        </div>
      )}
    </div>
  );
}

export interface NavItem { to: string; label: string; icon: string; end?: boolean; badge?: number }

export function AppShell({ nav, children, tour }: { nav: NavItem[]; children?: ReactNode; tour?: TourKey }) {
  const { t } = useTranslation();
  const { me, org, logout } = useSession();
  const navigate = useNavigate();
  const [mismatch, setMismatch] = useState(false);
  useEffect(() => {
    const on = () => setMismatch(true);
    window.addEventListener("stocklink:org-mismatch", on);
    return () => window.removeEventListener("stocklink:org-mismatch", on);
  }, []);
  return (
    <div className="min-h-screen pb-20 lg:pb-0">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:p-2">{t("common.skip_to_content")}</a>
      <header className="sticky top-0 z-20 border-b border-navy-100 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-2 px-3 py-1">
          <Link to={homePath(me)} aria-label={t("nav.home")}><Logo /></Link>
          <div className="flex items-center gap-1">
            <OrgSwitcher />
            <NotificationBell />
            {tour && (
              <button type="button" onClick={replayTour} aria-label={t("tour.guide_aria")} className="min-h-touch rounded-lg px-3 text-sm font-semibold text-navy hover:bg-navy-100">
                <span aria-hidden>❓</span><span className="ms-1 hidden sm:inline">{t("tour.guide")}</span>
              </button>
            )}
            <LanguageToggle />
            <button type="button" className="min-h-touch rounded-lg px-3 text-sm font-semibold text-navy hover:bg-navy-100" onClick={async () => { await logout(); navigate("/login"); }}>
              {t("nav.logout")}
            </button>
          </div>
        </div>
        <nav aria-label={t("nav.main")} className="mx-auto hidden max-w-7xl gap-1 px-3 pb-1 lg:flex">
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => cx("min-h-touch inline-flex items-center gap-1 rounded-lg px-3 text-sm font-semibold", isActive ? "bg-navy text-white" : "text-navy hover:bg-navy-100")}>
              <span aria-hidden>{n.icon}</span>{n.label}
              {!!n.badge && <span className="rounded-full bg-petrol px-1.5 text-xs text-white tabular-nums">{n.badge}</span>}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-3 py-4">
        {mismatch && (
          <div className="mb-3"><Alert tone="danger" title={t("errors.org_mismatch_title")} action={<Button onClick={() => window.location.reload()}>{t("common.reload")}</Button>}>{t("errors.org_mismatch")}</Alert></div>
        )}
        {org?.status === "SUSPENDED" && <div className="mb-3"><Alert tone="danger" title={t("org.suspended_title")}>{org.public_reason || t("org.suspended")}</Alert></div>}
        {org?.kind === "WHOLESALER" && org.subscription && !org.subscription.active && (
          <div className="mb-3"><Alert tone="warn" title={t("plan.expired_title")} action={<Link className="font-semibold underline" to="/sell/plan">{t("plan.see")}</Link>}>{t("plan.expired_banner")}</Alert></div>
        )}
        {children ?? <Outlet />}
      </main>
      {tour && <ProductTour tourKey={tour} />}
      <nav aria-label={t("nav.main")} className="fixed inset-x-0 bottom-0 z-20 grid border-t border-navy-100 bg-white lg:hidden" style={{ gridTemplateColumns: `repeat(${nav.length}, minmax(0,1fr))` }}>
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => cx("relative flex min-h-[56px] flex-col items-center justify-center text-[11px] font-semibold", isActive ? "text-petrol" : "text-navy-500")}>
            <span aria-hidden className="text-lg leading-none">{n.icon}</span>
            {n.label}
            {!!n.badge && <span className="absolute end-3 top-1 rounded-full bg-petrol px-1 text-[10px] text-white tabular-nums">{n.badge}</span>}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
