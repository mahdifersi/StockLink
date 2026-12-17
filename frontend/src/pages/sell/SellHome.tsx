import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import type { Metrics, OrderSummary } from "@/api/types";
import { MetricsPanel, PeriodPicker, type Period } from "@/components/MetricsPanel";
import { Alert, Card, EmptyState, Money, PageHeader, QueryState, Stat } from "@/components/ui";
import { formatDate, timeLeft } from "@/lib/format";
import { useSession } from "@/lib/session";
import { OrderStatusBadge } from "@/pages/orders/Orders";

interface SellerDashboard {
  to_accept: OrderSummary[]; to_accept_count: number; preparing: OrderSummary[]; preparing_count: number; ready_for_pickup_count: number; shipped_count: number;
  low_stock: { offer_id: string; sku: string; name_fr: string; available_qty: number; threshold: number }[]; low_stock_count: number; open_incidents: number;
  metrics?: Metrics; definitions?: Record<string, string>; awaiting_payment_count?: number;
  recent_payments?: { order_id: string; reference: string; kind: string; amount_millimes: number; occurred_on: string; method: string }[];
}

function OrderList({ orders }: { orders: OrderSummary[] }) {
  const { t } = useTranslation();
  if (!orders.length) return <p className="text-sm text-navy-500">{t("sell_home.nothing")}</p>;
  return (
    <ul className="divide-y divide-navy-100">
      {orders.map((o) => (
        <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
          <Link className="font-semibold text-petrol underline" to={`/sell/orders/${o.id}`}><bdi>{o.reference}</bdi></Link>
          <span>{o.buyer_name} · {o.ship_city || t("cart.pickup")}</span>
          <span className="flex items-center gap-2">
            {o.status === "SUBMITTED" && <span className={o.overdue ? "font-semibold text-danger" : "text-warn"}>{o.overdue ? t("orders.overdue") : timeLeft(o.accept_deadline).label}</span>}
            <OrderStatusBadge status={o.status} />
            {o.total_millimes !== undefined && <Money value={o.total_millimes} />}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function SellHomePage() {
  const { t, i18n } = useTranslation();
  const { org, can } = useSession();
  const [period, setPeriod] = useState<Period>({ from: "", to: "" });
  const q = useQuery({ queryKey: ["sell-dashboard", period], queryFn: () => api.get<SellerDashboard>("/api/v1/seller/dashboard", {}, { ...period }), refetchInterval: 60_000 });
  const d = q.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("sell_home.title", { name: org?.display_name })} />
      {org?.subscription && !org.subscription.active && <Alert tone="danger" title={t("plan.expired_title")} action={can("subscription.manage") ? <Link className="font-semibold underline" to="/sell/plan">{t("plan.renew")}</Link> : undefined}>{t("plan.expired_help")}</Alert>}
      <QueryState query={q}>
        {d && (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <Stat label={t("sell_home.to_accept")} value={<Link className="underline" to="/sell/orders?group=todo">{d.to_accept_count}</Link>} />
              <Stat label={t("sell_home.preparing")} value={d.preparing_count} />
              <Stat label={t("sell_home.handover")} value={d.ready_for_pickup_count + d.shipped_count} help={t("sell_home.handover_help")} />
              <Stat label={t("sell_home.low_stock")} value={<Link className="underline" to="/sell/stock?low=1">{d.low_stock_count}</Link>} />
              <Stat label={t("sell_home.incidents")} value={<Link className="underline" to="/sell/incidents">{d.open_incidents}</Link>} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Card><h2 className="mb-2 font-bold text-navy">{t("sell_home.to_accept")}</h2><OrderList orders={d.to_accept} /></Card>
              <Card><h2 className="mb-2 font-bold text-navy">{t("sell_home.preparing")}</h2><OrderList orders={d.preparing} /></Card>
            </div>
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("sell_home.low_stock")}</h2>
              {d.low_stock.length === 0 ? <p className="text-sm text-navy-500">{t("sell_home.stock_ok")}</p> : (
                <ul className="text-sm">{d.low_stock.map((b) => <li key={b.offer_id} className="flex justify-between py-1"><span><bdi>{b.sku}</bdi> · {b.name_fr}</span><span className="text-warn">{t("sell_home.available_vs", { n: b.available_qty, threshold: b.threshold })}</span></li>)}</ul>
              )}
            </Card>
            {d.metrics && d.definitions && (
              <Card>
                <div className="mb-3 flex flex-wrap items-end justify-between gap-2"><h2 className="font-bold text-navy">{t("reports.title")}</h2><PeriodPicker value={period} onChange={setPeriod} /></div>
                <MetricsPanel metrics={d.metrics} definitions={d.definitions} side="sell" />
                <p className="mt-3 text-sm">{t("sell_home.awaiting_payment", { n: d.awaiting_payment_count ?? 0 })}</p>
                {d.recent_payments && d.recent_payments.length > 0 ? (
                  <ul className="mt-2 text-sm">{d.recent_payments.map((p, i) => <li key={i}><Link className="text-petrol underline" to={`/sell/orders/${p.order_id}`}><bdi>{p.reference}</bdi></Link> · {t(`payment_kind.${p.kind}`)} <Money value={p.amount_millimes} /> · {formatDate(p.occurred_on, i18n.language)}</li>)}</ul>
                ) : <EmptyState title={t("sell_home.no_payments")} />}
              </Card>
            )}
          </>
        )}
      </QueryState>
    </div>
  );
}
