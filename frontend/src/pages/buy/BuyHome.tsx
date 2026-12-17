import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import type { Address, Metrics, Offer, OrderSummary, Seller } from "@/api/types";
import { MetricsPanel, PeriodPicker, type Period } from "@/components/MetricsPanel";
import { Badge, Button, Card, EmptyState, Money, PageHeader, QueryState, Select, Stat } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { OrderStatusBadge } from "@/pages/orders/Orders";

import { OfferCard } from "./OfferCard";

interface BuyerDashboard { recent_orders: OrderSummary[]; in_progress_count: number; to_confirm_count: number; cart_line_count: number; cart_total_millimes: number; metrics: Metrics; definitions: Record<string, string> }

export function BuyHomePage() {
  const { t, i18n } = useTranslation();
  const { org } = useSession();
  const [period, setPeriod] = useState<Period>({ from: "", to: "" });
  const q = useQuery({ queryKey: ["buy-dashboard", period], queryFn: () => api.get<BuyerDashboard>("/api/v1/buy/dashboard", {}, { ...period }) });
  const d = q.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("buy_home.title", { name: org?.display_name })} actions={<Link to="/buy/catalog" className="rounded-lg bg-petrol px-4 py-2 font-semibold text-white">{t("buy_home.search")}</Link>} />
      <QueryState query={q}>
        {d && (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label={t("buy_home.in_progress")} value={<Link className="underline" to="/buy/orders?group=active">{d.in_progress_count}</Link>} />
              <Stat label={t("buy_home.to_confirm")} value={<Link className="underline" to="/buy/orders?group=handed">{d.to_confirm_count}</Link>} help={t("buy_home.to_confirm_help")} />
              <Stat label={t("buy_home.cart")} value={<Link className="underline" to="/buy/cart">{d.cart_line_count}</Link>} />
              <Stat label={t("buy_home.cart_total")} value={<Money value={d.cart_total_millimes} strong />} />
            </div>
            <Card>
              <div className="mb-3 flex flex-wrap items-end justify-between gap-2"><h2 className="font-bold text-navy">{t("reports.title")}</h2><PeriodPicker value={period} onChange={setPeriod} /></div>
              <MetricsPanel metrics={d.metrics} definitions={d.definitions} side="buy" />
            </Card>
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("buy_home.recent")}</h2>
              {d.recent_orders.length === 0 ? <EmptyState title={t("orders.empty")} action={<Link className="text-petrol underline" to="/buy/catalog">{t("orders.browse")}</Link>} /> : (
                <ul className="divide-y divide-navy-100">
                  {d.recent_orders.map((o) => (
                    <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                      <Link className="font-semibold text-petrol underline" to={`/buy/orders/${o.id}`}><bdi>{o.reference}</bdi></Link>
                      <span className="text-sm">{o.seller_name} · {formatDateTime(o.submitted_at, i18n.language)}</span>
                      <span className="flex items-center gap-2"><OrderStatusBadge status={o.status} /><Money value={o.total_millimes} /></span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </QueryState>
    </div>
  );
}

export function FavoritesPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["favorites"], queryFn: () => api.get<Offer[]>("/api/v1/favorites") });
  return (
    <div>
      <PageHeader title={t("favorites.title")} />
      <QueryState query={q} empty={q.data?.length === 0 ? <EmptyState title={t("favorites.empty")} action={<Link className="text-petrol underline" to="/buy/catalog">{t("orders.browse")}</Link>} /> : undefined}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {q.data?.map((o) => (
            <div key={o.id} className="relative">
              {o.unavailable && <div className="mb-1"><Badge tone="warn">{t("favorites.unavailable")}</Badge></div>}
              <OfferCard offer={o} backTo="/buy/favorites" />
            </div>
          ))}
        </div>
      </QueryState>
    </div>
  );
}

export function SuppliersPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const addresses = useQuery({ queryKey: ["addresses"], queryFn: () => api.get<Address[]>("/api/v1/organization/addresses") });
  const [addressId, setAddressId] = useState<string>("");
  const effective = addressId || addresses.data?.find((a) => a.is_default)?.id || addresses.data?.[0]?.id || "";
  const q = useQuery({ queryKey: ["sellers", effective], queryFn: () => api.get<Seller[]>("/api/v1/sellers", {}, { address_id: effective || undefined }) });
  const follow = useMutation({
    mutationFn: (s: Seller) => (s.followed ? api.del("/api/v1/sellers/{seller_id}/follow", { seller_id: s.id }) : api.post("/api/v1/sellers/{seller_id}/follow", {}, { seller_id: s.id })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sellers"] }),
  });
  return (
    <div>
      <PageHeader title={t("suppliers.title")} subtitle={t("suppliers.subtitle")} />
      {addresses.data && addresses.data.length > 0 && (
        <div className="mb-3 max-w-sm">
          <label htmlFor="sup-addr" className="text-sm font-medium">{t("cart.address")}</label>
          <Select id="sup-addr" value={effective} onChange={(e) => setAddressId(e.target.value)}>{addresses.data.map((a) => <option key={a.id} value={a.id}>{a.label} — {a.city}</option>)}</Select>
        </div>
      )}
      <QueryState query={q} empty={q.data?.length === 0 ? <EmptyState title={t("suppliers.empty")} /> : undefined}>
        <ul className="grid gap-3 sm:grid-cols-2">
          {q.data?.map((s) => (
            <li key={s.id}>
              <Card className="flex h-full flex-col gap-2">
                <div className="flex items-start justify-between gap-2">
                  <div><h2 className="font-bold text-navy">{s.name}</h2><p className="text-xs text-navy-500">{s.city}</p></div>
                  <Button variant="secondary" aria-pressed={s.followed} onClick={() => follow.mutate(s)} disabled={follow.isPending}>{s.followed ? `★ ${t("suppliers.following")}` : `☆ ${t("suppliers.follow")}`}</Button>
                </div>
                <div className="flex flex-wrap gap-2 text-sm">
                  {s.delivers_to_address ? <Badge tone="ok">{t("suppliers.delivers")} · <Money value={s.delivery_fee_millimes} /> · {t("offer.lead_time", { n: s.lead_time_days })}</Badge> : <Badge tone="neutral">{t("suppliers.no_delivery")}</Badge>}
                  {s.pickup_enabled && <Badge tone="info">{t("cart.pickup")}</Badge>}
                  {s.min_order_millimes > 0 && <span className="text-xs">{t("suppliers.minimum")} <Money value={s.min_order_millimes} /></span>}
                </div>
                <Link className="mt-auto text-sm font-semibold text-petrol underline" to={`/buy/catalog?seller=${s.id}`}>{t("suppliers.see_offers")}</Link>
              </Card>
            </li>
          ))}
        </ul>
      </QueryState>
    </div>
  );
}
