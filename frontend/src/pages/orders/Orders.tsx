import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, ApiError, fileUrl, newKey } from "@/api/client";
import type { IncidentSummary, Message, NextAction, OrderDetail, OrderSummary, Page, ReorderPreview } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, EmptyState, ErrorText, Field, Input, Money, PageHeader, Pagination, QueryState, Select, Tabs, Textarea } from "@/components/ui";
import { formatDate, formatDateTime, timeLeft, todayLocal } from "@/lib/format";
import { INCIDENT_TONE, ORDER_TONE, PAYMENT_TONE } from "@/lib/labels";
import { useSession } from "@/lib/session";

type Side = "buy" | "sell";
const GROUPS: Record<string, string> = {
  active: "SUBMITTED,ACCEPTED,PREPARING,SHIPPED,READY_FOR_PICKUP",
  todo: "SUBMITTED",
  handed: "DELIVERED,COLLECTED",
  done: "COMPLETED",
  closed: "REJECTED,CANCELLED,EXPIRED",
};

export function OrderStatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  return <Badge tone={ORDER_TONE[status] ?? "neutral"}>{t(`order_status.${status}`)}</Badge>;
}

export function OrdersPage({ side }: { side: Side }) {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const group = params.get("group") ?? "active";
  const page = Number(params.get("page") ?? "1");
  const q = params.get("q") ?? "";
  const set = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) { if (v) next.set(k, v); else next.delete(k); }
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  };
  const query = useQuery({
    queryKey: ["orders", side, group, page, q, params.get("sort")],
    queryFn: () => api.get<Page<OrderSummary>>("/api/v1/orders", {}, { status: group === "all" ? undefined : GROUPS[group], page, q, sort: params.get("sort") ?? (side === "sell" && group === "todo" ? "deadline" : undefined) }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
  const base = side === "buy" ? "/buy/orders" : "/sell/orders";
  return (
    <div>
      <PageHeader title={t("orders.title")} actions={<a className="text-sm font-semibold text-petrol underline" href={fileUrl("/api/v1/reports/orders.csv", {}, { status: group === "all" ? undefined : GROUPS[group] })}>{t("orders.export")}</a>} />
      <Tabs label={t("orders.filter")} value={group} onChange={(v) => set({ group: v })} options={["active", ...(side === "sell" ? ["todo"] : []), "handed", "done", "closed", "all"].map((v) => ({ value: v, label: t(`orders.groups.${v}`) }))} />
      <form className="mb-3 flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); set({ q: String(new FormData(e.currentTarget).get("q") ?? "") }); }}>
        <label htmlFor="orders-q" className="sr-only">{t("orders.search")}</label>
        <Input id="orders-q" name="q" defaultValue={q} placeholder={t("orders.search")} />
        <Button type="submit" variant="secondary">{t("common.search")}</Button>
      </form>
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("orders.empty")}>{side === "buy" && <Link className="text-petrol underline" to="/buy/catalog">{t("orders.browse")}</Link>}</EmptyState> : undefined}>
        <ul className="flex flex-col gap-2">
          {query.data?.results.map((o) => (
            <li key={o.id}>
              <Link to={`${base}/${o.id}`} className="flex flex-col gap-1 rounded-xl border border-navy-100 bg-white p-3 hover:border-petrol focus-visible:outline focus-visible:outline-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="font-semibold text-navy"><bdi>{o.reference}</bdi> · {side === "buy" ? o.seller_name : o.buyer_name}</p>
                  <p className="text-xs text-navy-500">{formatDateTime(o.submitted_at, i18n.language)} · {t(`cart.${o.method === "DELIVERY" ? "delivery" : "pickup"}`)}{o.ship_city ? ` · ${o.ship_city}` : ""}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {o.status === "SUBMITTED" && <span className={o.overdue ? "text-xs font-semibold text-danger" : "text-xs text-warn"}>{o.overdue ? t("orders.overdue") : t("orders.deadline", { time: timeLeft(o.accept_deadline).label })}</span>}
                  <OrderStatusBadge status={o.status} />
                  <Badge tone={PAYMENT_TONE[o.payment_status]}>{t(`payment_status.${o.payment_status}`)}</Badge>
                  {o.total_millimes !== undefined && <Money value={o.total_millimes} strong />}
                </div>
              </Link>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={(p) => set({ page: String(p) })} />
      </QueryState>
    </div>
  );
}

function useOrder(id: string) {
  return useQuery({ queryKey: ["order", id], queryFn: () => api.get<OrderDetail>("/api/v1/orders/{order_id}", { order_id: id }), refetchInterval: 30_000 });
}

export function OrderDetailPage({ side }: { side: Side }) {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation();
  const q = useOrder(id);
  const o = q.data;
  return (
    <QueryState query={q}>
      {o && (
        <div className="flex flex-col gap-4">
          <PageHeader
            title={`${t("orders.order")} ${o.reference}`}
            subtitle={<span className="flex flex-wrap items-center gap-2"><OrderStatusBadge status={o.status} /><Badge tone={PAYMENT_TONE[o.payment_status]}>{t(`payment_status.${o.payment_status}`)}</Badge><span>{side === "buy" ? o.seller_name : o.buyer_name}</span></span>}
            actions={<Documents order={o} />}
          />
          {o.status === "SUBMITTED" && <Alert tone={o.overdue ? "danger" : "warn"}>{o.overdue ? t("orders.overdue_help") : t("orders.deadline_help", { time: formatDateTime(o.accept_deadline, i18n.language) })}</Alert>}
          {o.closed_reason && <Alert tone="info" title={t("orders.closed_reason")}>{o.closed_reason}</Alert>}
          <Actions order={o} />
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="flex flex-col gap-4 lg:col-span-2">
              <Items order={o} />
              <Incidents order={o} side={side} />
              <Thread orderId={o.id} />
            </div>
            <div className="flex flex-col gap-4">
              <Card>
                <h2 className="mb-2 font-bold text-navy">{o.method === "DELIVERY" ? t("cart.delivery") : t("cart.pickup")}</h2>
                {o.method === "DELIVERY" ? (
                  <p className="text-sm">{o.recipient_name} · <bdi dir="ltr">{o.recipient_phone}</bdi><br />{o.ship_line}, {o.ship_city}</p>
                ) : <p className="text-sm">{o.pickup_address}</p>}
                <p className="mt-1 text-xs text-navy-500">{t("offer.lead_time", { n: o.lead_time_days })}</p>
              </Card>
              <Payments order={o} />
              <Timeline order={o} />
              {side === "buy" && ["DELIVERED", "COLLECTED", "COMPLETED", "CANCELLED", "REJECTED", "EXPIRED"].includes(o.status) && <Reorder orderId={o.id} />}
            </div>
          </div>
        </div>
      )}
    </QueryState>
  );
}

function Documents({ order: o }: { order: OrderDetail }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap gap-2 print:hidden">
      {o.total_millimes !== undefined && <a className="rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm font-semibold" href={fileUrl("/api/v1/orders/{order_id}/documents/{kind}", { order_id: o.id, kind: "purchase_order" })}>{t("orders.purchase_order")}</a>}
      <a className="rounded-lg border border-navy-100 bg-white px-3 py-2 text-sm font-semibold" href={fileUrl("/api/v1/orders/{order_id}/documents/{kind}", { order_id: o.id, kind: "delivery_note" })}>{t("orders.delivery_note")}</a>
      {o.side === "SELLER" && <Button variant="secondary" onClick={() => window.print()}>{t("orders.print")}</Button>}
    </div>
  );
}

function Items({ order: o }: { order: OrderDetail }) {
  const { t, i18n } = useTranslation();
  const amounts = o.total_millimes !== undefined;
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("orders.items")}</h2>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-start text-xs text-navy-500"><th className="py-1 text-start">{t("offer.product")}</th><th className="text-end">{t("orders.qty")}</th>{amounts && <><th className="text-end">{t("orders.unit_price")}</th><th className="text-end">{t("orders.line_total")}</th></>}</tr></thead>
          <tbody className="divide-y divide-navy-100">
            {o.items.map((i) => (
              <tr key={i.id}>
                <td className="py-2"><span className="font-medium">{i18n.language === "ar" && i.product_name_ar ? i.product_name_ar : i.product_name_fr}</span> <span className="text-navy-500">{i.variant}</span><br /><span className="text-xs text-navy-500"><bdi>{i.sku}</bdi> · {t(`units.${i.sale_unit}`)} × {i.pieces_per_unit}{i.returned_qty > 0 ? ` · ${t("orders.returned", { n: i.returned_qty })}` : ""}</span></td>
                <td className="text-end tabular-nums">{i.qty}</td>
                {amounts && <><td className="text-end"><Money value={i.unit_price_millimes} />{i.tier_min_qty ? <span className="block text-xs text-navy-500">{t("offer.tier_from", { n: i.tier_min_qty })}</span> : null}</td><td className="text-end"><Money value={i.line_total_millimes} /></td></>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {amounts && (
        <dl className="mt-2 grid grid-cols-2 gap-1 border-t border-navy-100 pt-2 text-sm">
          <dt>{t("cart.subtotal")}</dt><dd className="text-end"><Money value={o.subtotal_millimes} /></dd>
          {o.discount_millimes ? <><dt className="text-ok">{t("promo.discount_line", { code: o.promo_code })}</dt><dd className="text-end text-ok">−<Money value={o.discount_millimes} /></dd></> : null}
          <dt>{t("cart.fee")}</dt><dd className="text-end"><Money value={o.fee_millimes} /></dd>
          <dt className="font-semibold">{t("checkout.order_total")}</dt><dd className="text-end"><Money value={o.total_millimes} strong /></dd>
        </dl>
      )}
      {!amounts && <p className="mt-2 text-xs text-navy-500">{t("orders.amounts_hidden")}</p>}
    </Card>
  );
}

const PRIMARY = new Set(["accept", "prepare", "ship", "ready_for_pickup", "collect", "deliver", "complete"]);
const DANGER = new Set(["reject", "cancel", "seller_cancel", "request_cancellation"]);

function Actions({ order: o }: { order: OrderDetail }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [open, setOpen] = useState<NextAction | null>(null);
  const [reason, setReason] = useState("");
  const [deliveredOn, setDeliveredOn] = useState(todayLocal());
  const m = useMutation({
    mutationFn: (a: NextAction) => api.post<OrderDetail>("/api/v1/orders/{order_id}/transitions", { action: a.action, version: o.version, reason, ...(a.action === "deliver" ? { delivered_on: deliveredOn } : {}) }, { order_id: o.id }),
    onSuccess: (data) => { qc.setQueryData(["order", o.id], data); void qc.invalidateQueries({ queryKey: ["orders"] }); setOpen(null); setReason(""); },
    onError: (e: ApiError) => { if (e.code === "VERSION_CONFLICT" || e.status === 409) void qc.invalidateQueries({ queryKey: ["order", o.id] }); },
  });
  const transitions = (o.next_actions ?? []).filter((a) => !["record_payment", "record_refund", "open_incident", "receive_return"].includes(a.action));
  if (!transitions.length) return null;
  const run = (a: NextAction) => { m.reset(); if (a.confirm || a.reason_required || a.action === "deliver") setOpen(a); else m.mutate(a); };
  return (
    <Card className="print:hidden">
      <h2 className="mb-2 font-bold text-navy">{t("orders.next_steps")}</h2>
      {m.error && !open && <div className="mb-2"><ErrorText error={m.error} /></div>}
      <div className="flex flex-wrap gap-2">
        {transitions.map((a) => (
          <Button key={a.action} variant={PRIMARY.has(a.action) ? "primary" : DANGER.has(a.action) ? "danger" : "secondary"} onClick={() => run(a)} loading={m.isPending && m.variables?.action === a.action} disabled={m.isPending}>{t(`order_actions.${a.action}`)}</Button>
        ))}
      </div>
      <Dialog open={!!open} title={open ? t(`order_actions.${open.action}`) : ""} onClose={() => setOpen(null)} footer={
        <>
          <Button variant="secondary" onClick={() => setOpen(null)}>{t("common.cancel")}</Button>
          <Button variant={open && DANGER.has(open.action) ? "danger" : "primary"} loading={m.isPending} disabled={!!open?.reason_required && reason.trim().length < 3} onClick={() => open && m.mutate(open)}>{t("common.confirm")}</Button>
        </>
      }>
        <p className="mb-2 text-sm">{open && t(`order_actions_help.${open.action}`)}</p>
        {open?.action === "deliver" && <Field label={t("orders.delivered_on")} htmlFor="delivered-on"><Input id="delivered-on" type="date" max={todayLocal()} value={deliveredOn} onChange={(e) => setDeliveredOn(e.target.value)} /></Field>}
        {open?.reason_required && <Field label={t("orders.reason")} htmlFor="reason"><Textarea id="reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} rows={3} /></Field>}
        {m.error && <div className="mt-2"><ErrorText error={m.error} /></div>}
      </Dialog>
    </Card>
  );
}

function Payments({ order: o }: { order: OrderDetail }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const action = o.next_actions?.find((a) => a.action === "record_payment" || a.action === "record_refund");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ method: "ESPECES", occurred_on: todayLocal(), reference: "" });
  const kind = action?.action === "record_refund" ? "REFUND" : "PAYMENT";
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/orders/{order_id}/payments", { kind, amount_millimes: o.total_millimes, version: o.version, ...form }, { order_id: o.id }),
    onSuccess: () => { setOpen(false); void qc.invalidateQueries({ queryKey: ["order", o.id] }); void qc.invalidateQueries({ queryKey: ["orders"] }); },
  });
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("orders.payment")}</h2>
      <p className="mb-2 text-xs text-navy-500">{t("orders.payment_note")}</p>
      {o.payments.length === 0 ? <p className="text-sm">{t("payment_status.UNPAID")}</p> : (
        <ul className="text-sm">
          {o.payments.map((p) => <li key={p.kind}>{t(`payment_kind.${p.kind}`)} · <Money value={p.amount_millimes} /> · {t(`payment_method.${p.method}`)} · {formatDate(p.occurred_on, i18n.language)}{p.reference ? ` · ${p.reference}` : ""}</li>)}
        </ul>
      )}
      {action && <Button className="mt-2" variant="secondary" onClick={() => setOpen(true)}>{t(`order_actions.${action.action}`)}</Button>}
      <Dialog open={open} title={t(`order_actions.${action?.action ?? "record_payment"}`)} onClose={() => setOpen(false)} footer={<><Button variant="secondary" onClick={() => setOpen(false)}>{t("common.cancel")}</Button><Button loading={m.isPending} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
        <p className="mb-2 text-sm">{t("orders.payment_amount")} <Money value={o.total_millimes} strong /></p>
        <div className="flex flex-col gap-2">
          <Field label={t("orders.payment_method")} htmlFor="pm"><Select id="pm" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>{["ESPECES", "CHEQUE", "VIREMENT", "TRAITE", "AUTRE"].map((v) => <option key={v} value={v}>{t(`payment_method.${v}`)}</option>)}</Select></Field>
          <Field label={t("orders.payment_date")} htmlFor="pd"><Input id="pd" type="date" max={todayLocal()} value={form.occurred_on} onChange={(e) => setForm({ ...form, occurred_on: e.target.value })} /></Field>
          <Field label={t("orders.payment_reference")} htmlFor="pr"><Input id="pr" maxLength={80} value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
        </div>
        {m.error && <div className="mt-2"><ErrorText error={m.error} /></div>}
      </Dialog>
    </Card>
  );
}

function Timeline({ order: o }: { order: OrderDetail }) {
  const { t, i18n } = useTranslation();
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("orders.history")}</h2>
      <ol className="flex flex-col gap-2 border-s-2 border-navy-100 ps-3 text-sm">
        {o.events.map((e, idx) => (
          <li key={idx}>
            <p className="font-medium">{e.from_status ? `${t(`order_status.${e.from_status}`)} → ` : ""}{t(`order_status.${e.to_status}`)}</p>
            <p className="text-xs text-navy-500">{formatDateTime(e.created_at, i18n.language)} · {e.actor}</p>
            {e.comment && <p className="text-xs">{e.comment}</p>}
          </li>
        ))}
      </ol>
    </Card>
  );
}

function Thread({ orderId }: { orderId: string }) {
  const { t, i18n } = useTranslation();
  const { can } = useSession();
  const qc = useQueryClient();
  const [body, setBody] = useState("");
  const q = useQuery({ queryKey: ["messages", orderId], queryFn: () => api.get<Page<Message>>("/api/v1/orders/{order_id}/messages", { order_id: orderId }, { page_size: 50 }), refetchInterval: 15_000, enabled: can("messages") });
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/orders/{order_id}/messages", { body }, { order_id: orderId }),
    onSuccess: () => { setBody(""); void qc.invalidateQueries({ queryKey: ["messages", orderId] }); },
  });
  if (!can("messages")) return null;
  const items = [...(q.data?.results ?? [])].reverse();
  return (
    <Card className="print:hidden">
      <h2 className="mb-2 font-bold text-navy">{t("orders.messages")}</h2>
      <div aria-live="polite" className="mb-2 flex max-h-80 flex-col gap-2 overflow-y-auto">
        {items.length === 0 && <p className="text-sm text-navy-500">{t("orders.no_messages")}</p>}
        {items.map((msg) => (
          <div key={msg.id} className={msg.mine ? "ms-8 rounded-lg bg-petrol/10 p-2" : "me-8 rounded-lg bg-canvas p-2"}>
            <p className="whitespace-pre-wrap text-sm">{msg.body}</p>
            <p className="text-xs text-navy-500">{msg.author} · {msg.author_organization} · {formatDateTime(msg.created_at, i18n.language)}</p>
          </div>
        ))}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); if (body.trim()) m.mutate(); }} className="flex flex-col gap-2">
        <label htmlFor="msg" className="sr-only">{t("orders.message")}</label>
        <Textarea id="msg" rows={2} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} placeholder={t("orders.message")} />
        {m.error && <ErrorText error={m.error} />}
        <div><Button type="submit" loading={m.isPending} disabled={!body.trim()}>{t("orders.send")}</Button></div>
      </form>
    </Card>
  );
}

function Incidents({ order: o, side }: { order: OrderDetail; side: Side }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const canOpen = o.next_actions?.some((a) => a.action === "open_incident");
  const canReturn = o.next_actions?.some((a) => a.action === "receive_return");
  const [open, setOpen] = useState(false);
  const [ret, setRet] = useState(false);
  const [form, setForm] = useState({ kind: "MISSING", description: "", lines: {} as Record<number, string> });
  const [rform, setRform] = useState({ order_item_id: o.items[0]?.id ?? 0, qty_received: "1", qty_resaleable: "1", comment: "", incident_id: "", key: newKey() });
  const create = useMutation({
    mutationFn: () => api.post<IncidentSummary>("/api/v1/orders/{order_id}/incidents", {
      kind: form.kind, description: form.description,
      lines: Object.entries(form.lines).filter(([, v]) => Number(v) > 0).map(([k, v]) => ({ order_item_id: Number(k), qty: Number(v) })),
    }, { order_id: o.id }),
    onSuccess: () => { setOpen(false); void qc.invalidateQueries({ queryKey: ["order", o.id] }); },
  });
  const receive = useMutation({
    mutationFn: () => api.post("/api/v1/orders/{order_id}/returns", { order_item_id: rform.order_item_id, qty_received: Number(rform.qty_received), qty_resaleable: Number(rform.qty_resaleable), comment: rform.comment, incident_id: rform.incident_id || null, client_key: rform.key }, { order_id: o.id }),
    onSuccess: () => { setRet(false); setRform((r) => ({ ...r, key: newKey() })); void qc.invalidateQueries({ queryKey: ["order", o.id] }); },
  });
  if (!o.incidents.length && !canOpen && !canReturn) return null;
  return (
    <Card className="print:hidden">
      <h2 className="mb-2 font-bold text-navy">{t("incidents.title")}</h2>
      {o.incidents.length === 0 ? <p className="text-sm text-navy-500">{t("incidents.none")}</p> : (
        <ul className="mb-2 flex flex-col gap-1 text-sm">
          {o.incidents.map((i) => <li key={i.id}><Link className="text-petrol underline" to={`/${side}/incidents/${i.id}`}>{t(`incident_kind.${i.kind}`)}</Link> · <Badge tone={INCIDENT_TONE[i.status]}>{t(`incident_status.${i.status}`)}</Badge> · {formatDate(i.created_at, i18n.language)}</li>)}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {canOpen && <Button variant="secondary" onClick={() => setOpen(true)}>{t("incidents.open")}</Button>}
        {canReturn && <Button variant="secondary" onClick={() => setRet(true)}>{t("returns.receive")}</Button>}
      </div>
      <Dialog open={open} title={t("incidents.open")} onClose={() => setOpen(false)} footer={<><Button variant="secondary" onClick={() => setOpen(false)}>{t("common.cancel")}</Button><Button loading={create.isPending} disabled={form.description.trim().length < 5} onClick={() => create.mutate()}>{t("common.send")}</Button></>}>
        <div className="flex flex-col gap-2">
          <Field label={t("incidents.kind")} htmlFor="ik"><Select id="ik" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{["MISSING", "LATE", "DAMAGED", "WRONG_QTY"].map((k) => <option key={k} value={k}>{t(`incident_kind.${k}`)}</option>)}</Select></Field>
          <Field label={t("incidents.description")} htmlFor="idesc"><Textarea id="idesc" rows={3} maxLength={4000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          {form.kind !== "LATE" && <fieldset className="flex flex-col gap-1"><legend className="text-sm font-medium">{t("incidents.lines")}</legend>
            {o.items.map((i) => <label key={i.id} className="flex items-center justify-between gap-2 text-sm"><span>{i.product_name_fr} ({i.qty})</span><Input className="w-24" type="number" min={0} max={i.qty} value={form.lines[i.id] ?? ""} onChange={(e) => setForm({ ...form, lines: { ...form.lines, [i.id]: e.target.value } })} aria-label={`${t("orders.qty")} ${i.sku}`} /></label>)}
          </fieldset>}
          {create.error && <ErrorText error={create.error} />}
        </div>
      </Dialog>
      <Dialog open={ret} title={t("returns.receive")} onClose={() => setRet(false)} footer={<><Button variant="secondary" onClick={() => setRet(false)}>{t("common.cancel")}</Button><Button loading={receive.isPending} onClick={() => receive.mutate()}>{t("common.confirm")}</Button></>}>
        <div className="flex flex-col gap-2">
          <p className="text-sm text-navy-500">{t("returns.help")}</p>
          <Field label={t("offer.product")} htmlFor="ri"><Select id="ri" value={rform.order_item_id} onChange={(e) => setRform({ ...rform, order_item_id: Number(e.target.value) })}>{o.items.map((i) => <option key={i.id} value={i.id}>{i.sku} — {i.product_name_fr} ({i.qty - i.returned_qty})</option>)}</Select></Field>
          <Field label={t("returns.received")} htmlFor="rq"><Input id="rq" type="number" min={1} value={rform.qty_received} onChange={(e) => setRform({ ...rform, qty_received: e.target.value })} /></Field>
          <Field label={t("returns.resaleable")} htmlFor="rr" hint={t("returns.resaleable_help")}><Input id="rr" type="number" min={0} value={rform.qty_resaleable} onChange={(e) => setRform({ ...rform, qty_resaleable: e.target.value })} /></Field>
          {o.incidents.length > 0 && <Field label={t("incidents.title")} htmlFor="rinc"><Select id="rinc" value={rform.incident_id} onChange={(e) => setRform({ ...rform, incident_id: e.target.value })}><option value="">—</option>{o.incidents.map((i) => <option key={i.id} value={i.id}>{t(`incident_kind.${i.kind}`)} · {formatDate(i.created_at, i18n.language)}</option>)}</Select></Field>}
          <Field label={t("returns.comment")} htmlFor="rc"><Input id="rc" maxLength={240} value={rform.comment} onChange={(e) => setRform({ ...rform, comment: e.target.value })} /></Field>
          {receive.error && <ErrorText error={receive.error} />}
        </div>
      </Dialog>
    </Card>
  );
}

function Reorder({ orderId }: { orderId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [show, setShow] = useState(false);
  const preview = useQuery({ queryKey: ["reorder", orderId], queryFn: () => api.get<ReorderPreview>("/api/v1/orders/{order_id}/reorder", { order_id: orderId }), enabled: show });
  const apply = useMutation({
    mutationFn: () => api.post("/api/v1/orders/{order_id}/reorder", {}, { order_id: orderId }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["cart"] }); navigate("/buy/cart"); },
  });
  return (
    <Card className="print:hidden">
      <h2 className="mb-2 font-bold text-navy">{t("reorder.title")}</h2>
      {!show ? <Button variant="secondary" onClick={() => setShow(true)}>{t("reorder.preview")}</Button> : (
        <QueryState query={preview}>
          {preview.data && (
            <div className="text-sm">
              <ul className="mb-2 divide-y divide-navy-100">
                {preview.data.lines.map((l) => (
                  <li key={l.order_item_id} className="py-1">
                    <p className="font-medium">{l.name_fr} · {l.qty}{l.qty !== l.previous_qty ? ` (${t("reorder.was", { n: l.previous_qty })})` : ""}</p>
                    {l.addable ? <p className="text-xs"><Money value={l.previous_line_total_millimes} /> → <Money value={l.line_total_millimes} /></p> : <p className="text-xs text-danger">{l.problems.map((p) => t(`codes.${p}`, { defaultValue: p })).join(" · ")}</p>}
                    {l.qty_note && <p className="text-xs text-warn">{t(`codes.${l.qty_note}`, { defaultValue: l.qty_note })}</p>}
                  </li>
                ))}
              </ul>
              <p>{t("reorder.difference")} <Money value={preview.data.difference_millimes} strong /></p>
              <p className="mb-2 text-xs text-navy-500">{t("reorder.help")}</p>
              {apply.error && <ErrorText error={apply.error} />}
              <Button onClick={() => apply.mutate()} loading={apply.isPending} disabled={!preview.data.lines.some((l) => l.addable)}>{t("reorder.apply")}</Button>
            </div>
          )}
        </QueryState>
      )}
    </Card>
  );
}
