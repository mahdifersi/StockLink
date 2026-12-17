import { useTranslation } from "react-i18next";

import type { Metrics } from "@/api/types";
import { Field, Input, Money, Stat } from "@/components/ui";

export interface Period { from: string; to: string }

export function PeriodPicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-end gap-2">
      <Field label={t("reports.from")} htmlFor="period-from"><Input id="period-from" type="date" value={value.from} max={value.to || undefined} onChange={(e) => onChange({ ...value, from: e.target.value })} /></Field>
      <Field label={t("reports.to")} htmlFor="period-to"><Input id="period-to" type="date" value={value.to} min={value.from || undefined} onChange={(e) => onChange({ ...value, to: e.target.value })} /></Field>
    </div>
  );
}

/** Real figures from /reports; each tile carries the server-side definition as help text. */
export function MetricsPanel({ metrics, definitions, side }: { metrics: Metrics; definitions: Record<string, string>; side: "buy" | "sell" }) {
  const { t } = useTranslation();
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat label={t(`reports.${side}.delivered_volume`)} value={<Money value={metrics.delivered_volume_millimes} strong />} help={definitions.delivered_volume_millimes} />
      <Stat label={t("reports.delivered_orders")} value={metrics.delivered_orders} />
      <Stat label={t(`reports.${side}.net_collected`)} value={<Money value={metrics.net_collected_millimes} strong />} help={definitions.net_collected_millimes} />
      <Stat label={t("reports.orders_submitted")} value={<>{metrics.orders_submitted} · <Money value={metrics.orders_submitted_millimes} /></>} help={definitions.orders_submitted} />
    </div>
  );
}
