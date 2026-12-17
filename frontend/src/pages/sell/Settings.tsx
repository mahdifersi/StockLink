import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api, ApiError } from "@/api/client";
import type { DeliveryRule, Organization } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, ErrorText, Field, Input, Money, PageHeader, QueryState, Select, Textarea } from "@/components/ui";
import { formatAmount, parseTND } from "@/lib/format";
import { govName, useGovernorates } from "@/lib/reference";
import { useSession } from "@/lib/session";

const tnd = (m: number | null | undefined) => (m === null || m === undefined ? "" : formatAmount(m).replace(/\s/g, ""));

export function ShopSettingsPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["organization"], queryFn: () => api.get<Organization>("/api/v1/organization") });
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <PageHeader title={t("shop.title")} actions={<Link to="/sell/settings/delivery" className="text-sm font-semibold text-petrol underline">{t("delivery.title")}</Link>} />
      <QueryState query={q}>{q.data && <ShopForm key={q.data.version} org={q.data} />}</QueryState>
    </div>
  );
}

function ShopForm({ org }: { org: Organization }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { refresh } = useSession();
  const [f, setF] = useState({ display_name: org.display_name, opening_hours: org.opening_hours, description: org.description, pickup_enabled: org.pickup_enabled, pickup_address: org.pickup_address, pickup_lead_time_days: String(org.pickup_lead_time_days), min_order: tnd(org.min_order_millimes) });
  const [err, setErr] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: () => api.patch<Organization>("/api/v1/organization/shop", {
      display_name: f.display_name, opening_hours: f.opening_hours, description: f.description, pickup_enabled: f.pickup_enabled, pickup_address: f.pickup_address,
      pickup_lead_time_days: Number(f.pickup_lead_time_days) || 0, min_order_millimes: f.min_order ? parseTND(f.min_order) : 0, version: org.version,
    }),
    onSuccess: (o) => { qc.setQueryData(["organization"], o); void refresh(); },
    onError: (e: ApiError) => { if (e.code === "VERSION_CONFLICT") void qc.invalidateQueries({ queryKey: ["organization"] }); },
  });
  const submit = () => {
    if (f.min_order && parseTND(f.min_order) === null) { setErr(t("validation.amount")); return; }
    if (f.pickup_enabled && !f.pickup_address.trim()) { setErr(t("codes.PICKUP_ADDRESS_REQUIRED")); return; }
    setErr(null); m.mutate();
  };
  return (
    <Card>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Field label={t("shop.display_name")} htmlFor="sh-name"><Input id="sh-name" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label={t("shop.opening_hours")} htmlFor="sh-hours" hint={t("shop.opening_hours_help")}><Input id="sh-hours" value={f.opening_hours} onChange={(e) => setF({ ...f, opening_hours: e.target.value })} /></Field>
        <Field label={t("shop.description")} htmlFor="sh-desc"><Textarea id="sh-desc" rows={3} maxLength={2000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label={t("shop.min_order")} htmlFor="sh-min" hint={t("shop.min_order_help")}><Input id="sh-min" inputMode="decimal" dir="ltr" value={f.min_order} onChange={(e) => setF({ ...f, min_order: e.target.value })} /></Field>
        <fieldset className="flex flex-col gap-2 rounded-lg border border-navy-100 p-3">
          <legend className="px-1 text-sm font-semibold">{t("cart.pickup")}</legend>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.pickup_enabled} onChange={(e) => setF({ ...f, pickup_enabled: e.target.checked })} /> {t("shop.pickup_enabled")}</label>
          <Field label={t("shop.pickup_address")} htmlFor="sh-pa"><Input id="sh-pa" value={f.pickup_address} onChange={(e) => setF({ ...f, pickup_address: e.target.value })} /></Field>
          <Field label={t("shop.pickup_lead")} htmlFor="sh-pl"><Input id="sh-pl" type="number" min={0} max={60} value={f.pickup_lead_time_days} onChange={(e) => setF({ ...f, pickup_lead_time_days: e.target.value })} /></Field>
        </fieldset>
        {err && <Alert tone="danger">{err}</Alert>}
        {m.error && <ErrorText error={m.error} />}
        <div><Button type="submit" loading={m.isPending}>{t("common.save")}</Button>{m.isSuccess && <span className="ms-2 text-sm text-ok" role="status">{t("common.saved")}</span>}</div>
      </form>
    </Card>
  );
}

interface RuleForm { id?: string; version?: number; governorate: string; city: string; min_order: string; fee: string; free: string; lead_time_days: string }
const EMPTY: RuleForm = { governorate: "TUNIS", city: "", min_order: "0", fee: "0", free: "", lead_time_days: "1" };

export function DeliverySettingsPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const gov = useGovernorates();
  const { can } = useSession();
  const q = useQuery({ queryKey: ["delivery-rules"], queryFn: () => api.get<DeliveryRule[]>("/api/v1/seller/delivery-rules") });
  const [edit, setEdit] = useState<RuleForm | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (r: RuleForm) => {
      const body = { governorate: r.governorate, city: r.city, min_order_millimes: parseTND(r.min_order || "0"), fee_millimes: parseTND(r.fee || "0"), free_threshold_millimes: r.free ? parseTND(r.free) : null, lead_time_days: Number(r.lead_time_days) || 0 };
      return r.id ? api.patch("/api/v1/seller/delivery-rules/{rule_id}", { ...body, version: r.version }, { rule_id: r.id }) : api.post("/api/v1/seller/delivery-rules", body);
    },
    onSuccess: () => { setEdit(null); void qc.invalidateQueries({ queryKey: ["delivery-rules"] }); },
  });
  const disable = useMutation({ mutationFn: (id: string) => api.del("/api/v1/seller/delivery-rules/{rule_id}", { rule_id: id }), onSuccess: () => void qc.invalidateQueries({ queryKey: ["delivery-rules"] }) });
  const submit = () => {
    if (!edit) return;
    const amounts = [edit.min_order || "0", edit.fee || "0", ...(edit.free ? [edit.free] : [])];
    if (amounts.some((a) => parseTND(a) === null)) { setFormErr(t("validation.amount")); return; }
    if (edit.free && (parseTND(edit.free) ?? 0) < (parseTND(edit.min_order || "0") ?? 0)) { setFormErr(t("delivery.free_below_min")); return; }
    setFormErr(null); save.mutate(edit);
  };
  const manage = can("shop.manage");
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader title={t("delivery.title")} subtitle={t("delivery.subtitle")} actions={manage && <Button onClick={() => { save.reset(); setFormErr(null); setEdit({ ...EMPTY }); }}>{t("delivery.add")}</Button>} />
      <QueryState query={q}>
        {q.data?.length === 0 && <Alert tone="warn">{t("delivery.none")}</Alert>}
        <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-canvas text-xs text-navy-500"><tr><th className="p-2 text-start">{t("delivery.zone")}</th><th className="p-2 text-end">{t("delivery.min")}</th><th className="p-2 text-end">{t("delivery.fee")}</th><th className="p-2 text-end">{t("delivery.free")}</th><th className="p-2 text-end">{t("delivery.lead")}</th><th className="p-2" /></tr></thead>
            <tbody className="divide-y divide-navy-100">
              {q.data?.map((r) => (
                <tr key={r.id}>
                  <td className="p-2">{govName(gov.data, r.governorate, i18n.language)} {r.city ? <Badge tone="info">{r.city}</Badge> : <span className="text-xs text-navy-500">({t("delivery.whole_gov")})</span>}</td>
                  <td className="p-2 text-end"><Money value={r.min_order_millimes} /></td>
                  <td className="p-2 text-end"><Money value={r.fee_millimes} /></td>
                  <td className="p-2 text-end">{r.free_threshold_millimes === null ? "—" : <Money value={r.free_threshold_millimes} />}</td>
                  <td className="p-2 text-end">{t("offer.lead_time", { n: r.lead_time_days })}</td>
                  <td className="p-2">{manage && <div className="flex gap-1"><Button variant="secondary" onClick={() => { save.reset(); setFormErr(null); setEdit({ id: r.id, version: r.version, governorate: r.governorate, city: r.city, min_order: tnd(r.min_order_millimes), fee: tnd(r.fee_millimes), free: tnd(r.free_threshold_millimes), lead_time_days: String(r.lead_time_days) }); }}>{t("common.edit")}</Button><Button variant="ghost" onClick={() => disable.mutate(r.id)}>{t("delivery.disable")}</Button></div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </QueryState>
      <FeePreview />
      <Dialog open={!!edit} title={edit?.id ? t("common.edit") : t("delivery.add")} onClose={() => setEdit(null)} footer={<><Button variant="secondary" onClick={() => setEdit(null)}>{t("common.cancel")}</Button><Button loading={save.isPending} onClick={submit}>{t("common.save")}</Button></>}>
        {edit && (
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label={t("address.governorate")} htmlFor="dr-gov"><Select id="dr-gov" value={edit.governorate} onChange={(e) => setEdit({ ...edit, governorate: e.target.value })}>{gov.data?.map((g) => <option key={g.code} value={g.code}>{i18n.language === "ar" ? g.name_ar : g.name_fr}</option>)}</Select></Field>
            <Field label={t("delivery.city")} htmlFor="dr-city" hint={t("delivery.city_help")}><Input id="dr-city" value={edit.city} onChange={(e) => setEdit({ ...edit, city: e.target.value })} /></Field>
            <Field label={t("delivery.min")} htmlFor="dr-min"><Input id="dr-min" inputMode="decimal" dir="ltr" value={edit.min_order} onChange={(e) => setEdit({ ...edit, min_order: e.target.value })} /></Field>
            <Field label={t("delivery.fee")} htmlFor="dr-fee"><Input id="dr-fee" inputMode="decimal" dir="ltr" value={edit.fee} onChange={(e) => setEdit({ ...edit, fee: e.target.value })} /></Field>
            <Field label={t("delivery.free")} htmlFor="dr-free" hint={t("delivery.free_help")}><Input id="dr-free" inputMode="decimal" dir="ltr" value={edit.free} onChange={(e) => setEdit({ ...edit, free: e.target.value })} /></Field>
            <Field label={t("delivery.lead")} htmlFor="dr-lead"><Input id="dr-lead" type="number" min={0} max={60} value={edit.lead_time_days} onChange={(e) => setEdit({ ...edit, lead_time_days: e.target.value })} /></Field>
            {formErr && <div className="sm:col-span-2"><Alert tone="danger">{formErr}</Alert></div>}
            {save.error && <div className="sm:col-span-2"><ErrorText error={save.error} /></div>}
          </div>
        )}
      </Dialog>
    </div>
  );
}

interface Preview { available: boolean; error?: string; lead_time_days?: number; subtotal_millimes?: number; min_order_millimes?: number; missing_millimes?: number; fee_millimes?: number; total_millimes?: number; meets_minimum?: boolean; free_delivery_missing_millimes?: number | null }

function FeePreview() {
  const { t, i18n } = useTranslation();
  const gov = useGovernorates();
  const [p, setP] = useState({ method: "DELIVERY", governorate: "TUNIS", city: "", subtotal: "100" });
  const [submitted, setSubmitted] = useState<typeof p | null>(null);
  const q = useQuery({
    queryKey: ["delivery-preview", submitted],
    queryFn: () => api.get<Preview>("/api/v1/seller/delivery-rules/preview", {}, { method: submitted?.method, governorate: submitted?.governorate, city: submitted?.city, subtotal_millimes: parseTND(submitted?.subtotal ?? "0") ?? 0 }),
    enabled: !!submitted,
  });
  const r = q.data;
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("delivery.preview")}</h2>
      <form className="grid gap-2 sm:grid-cols-5 sm:items-end" onSubmit={(e) => { e.preventDefault(); setSubmitted({ ...p }); }}>
        <Field label={t("delivery.method")} htmlFor="pv-m"><Select id="pv-m" value={p.method} onChange={(e) => setP({ ...p, method: e.target.value })}><option value="DELIVERY">{t("cart.delivery")}</option><option value="PICKUP">{t("cart.pickup")}</option></Select></Field>
        <Field label={t("address.governorate")} htmlFor="pv-g"><Select id="pv-g" value={p.governorate} onChange={(e) => setP({ ...p, governorate: e.target.value })}>{gov.data?.map((g) => <option key={g.code} value={g.code}>{i18n.language === "ar" ? g.name_ar : g.name_fr}</option>)}</Select></Field>
        <Field label={t("delivery.city")} htmlFor="pv-c"><Input id="pv-c" value={p.city} onChange={(e) => setP({ ...p, city: e.target.value })} /></Field>
        <Field label={t("cart.subtotal")} htmlFor="pv-s"><Input id="pv-s" inputMode="decimal" dir="ltr" value={p.subtotal} onChange={(e) => setP({ ...p, subtotal: e.target.value })} /></Field>
        <Button type="submit" variant="secondary">{t("delivery.compute")}</Button>
      </form>
      {q.error && <ErrorText error={q.error} />}
      {r && (
        <div className="mt-3 text-sm" role="status">
          {!r.available ? <Alert tone="warn">{t(`codes.${r.error}`, { defaultValue: r.error })}</Alert> : (
            <dl className="grid grid-cols-2 gap-1">
              <dt>{t("delivery.min")}</dt><dd className="text-end"><Money value={r.min_order_millimes} /></dd>
              <dt>{t("delivery.fee")}</dt><dd className="text-end"><Money value={r.fee_millimes} /></dd>
              <dt className="font-semibold">{t("checkout.order_total")}</dt><dd className="text-end"><Money value={r.total_millimes} strong /></dd>
              <dt>{t("delivery.lead")}</dt><dd className="text-end">{t("offer.lead_time", { n: r.lead_time_days })}</dd>
              {!r.meets_minimum && <dd className="col-span-2 text-danger">{t("cart.missing_for_minimum")} <Money value={r.missing_millimes} /></dd>}
              {r.free_delivery_missing_millimes ? <dd className="col-span-2 text-navy-500">{t("cart.free_delivery_in")} <Money value={r.free_delivery_missing_millimes} /></dd> : null}
            </dl>
          )}
        </div>
      )}
    </Card>
  );
}
