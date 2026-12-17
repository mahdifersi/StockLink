import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError, newKey } from "@/api/client";
import type { Address, CartGroup, Quote } from "@/api/types";
import { QuantityStepper } from "@/components/QuantityStepper";
import { Alert, Badge, Button, Card, EmptyState, ErrorText, Money, PageHeader, QueryState, Select } from "@/components/ui";
import { productName } from "@/lib/format";

import { useCart, useRemoveLine, useSetLine } from "./cartApi";
import { packLabel } from "./OfferCard";

interface Choice { selected: boolean; method: "DELIVERY" | "PICKUP" }
const STORE = "stocklink.cart.choices";

export function CartPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const addresses = useQuery({ queryKey: ["addresses"], queryFn: () => api.get<Address[]>("/api/v1/organization/addresses") });
  const def = addresses.data?.find((a) => a.is_default) ?? addresses.data?.[0];
  const [choices, setChoices] = useState<Record<string, Choice>>(() => JSON.parse(sessionStorage.getItem(STORE) ?? "{}"));
  useEffect(() => sessionStorage.setItem(STORE, JSON.stringify(choices)), [choices]);
  const [addressId, setAddressId] = useState<string | null>(() => sessionStorage.getItem("stocklink.cart.address"));
  const activeAddress = addresses.data?.find((a) => a.id === addressId) ?? def;
  useEffect(() => { if (activeAddress) sessionStorage.setItem("stocklink.cart.address", activeAddress.id); }, [activeAddress]);
  const cart = useCart(activeAddress?.id);
  const groups = cart.data?.groups ?? [];
  const choiceFor = (g: CartGroup): Choice => {
    const c = choices[g.seller.id];
    if (c) return c;
    const method = g.options.DELIVERY.available || !g.options.PICKUP.available ? "DELIVERY" : "PICKUP";
    return { selected: true, method };
  };
  const setChoice = (id: string, patch: Partial<Choice>, g: CartGroup) => setChoices((c) => ({ ...c, [id]: { ...choiceFor(g), ...patch } }));
  const [error, setError] = useState<unknown>(null);
  const [quoting, setQuoting] = useState(false);
  const selected = groups.filter((g) => choiceFor(g).selected);
  const perGroup = computeGroupTotals(groups, choiceFor);
  const selectedTotal = selected.reduce((s, g) => s + (perGroup[g.seller.id]?.total ?? 0), 0);
  const canQuote = selected.length > 0 && selected.every((g) => perGroup[g.seller.id]?.ok);
  const review = async () => {
    setError(null);
    setQuoting(true);
    try {
      const quote = await api.post<Quote>("/api/v1/checkout/quote", {
        groups: selected.map((g) => { const c = choiceFor(g); return { seller_id: g.seller.id, method: c.method, address_id: c.method === "DELIVERY" ? activeAddress?.id ?? null : null }; }),
      });
      // A fresh idempotency key per reviewed quote; kept for retries of this same confirmation.
      sessionStorage.setItem("stocklink.checkout", JSON.stringify({ quote, key: newKey() }));
      navigate("/buy/checkout");
    } catch (e) {
      setError(e);
    } finally {
      setQuoting(false);
    }
  };
  return (
    <div className="pb-28 lg:pb-0">
      <PageHeader title={t("cart.title")} subtitle={t("cart.no_reservation")} />
      <QueryState query={cart} empty={cart.data && groups.length === 0 ? <EmptyState title={t("cart.empty")} action={<Link className="font-semibold text-petrol underline" to="/buy/catalog">{t("cart.browse")}</Link>} /> : undefined}>
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <div className="flex flex-col gap-3">
            <Card className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <label htmlFor="cart-address" className="text-sm font-semibold text-navy">{t("cart.address")}</label>
              {addresses.data && addresses.data.length > 0 ? (
                <Select id="cart-address" className="sm:max-w-sm" value={activeAddress?.id ?? ""} onChange={(e) => setAddressId(e.target.value)}>
                  {addresses.data.map((a) => <option key={a.id} value={a.id}>{a.label} — {a.city}</option>)}
                </Select>
              ) : <Link className="text-sm text-petrol underline" to="/buy/account">{t("cart.add_address")}</Link>}
            </Card>
            {groups.map((g) => (
              <GroupCard key={g.seller.id} group={g} choice={choiceFor(g)} totals={perGroup[g.seller.id]} address={activeAddress}
                onChange={(p) => setChoice(g.seller.id, p, g)} />
            ))}
          </div>
          <aside className="fixed inset-x-0 bottom-14 z-10 border-t border-navy-100 bg-white p-3 lg:static lg:self-start lg:rounded-xl lg:border">
            <h2 className="font-bold text-navy">{t("cart.summary")}</h2>
            <p className="text-sm text-navy-500">{t("cart.selected_groups", { n: selected.length, total: groups.length })}</p>
            <p className="my-2 text-lg">{t("cart.total_selected")} <Money value={selectedTotal} strong /></p>
            {error ? <QuoteError error={error} /> : null}
            <Button block disabled={!canQuote} loading={quoting} onClick={review}>{t("cart.review")}</Button>
            {!canQuote && selected.length > 0 && <p className="mt-1 text-xs text-warn">{t("cart.fix_groups")}</p>}
          </aside>
        </div>
      </QueryState>
    </div>
  );
}

function QuoteError({ error }: { error: unknown }) {
  const { t } = useTranslation();
  const e = error as ApiError;
  return <div className="mb-2"><Alert tone="danger" title={t(`codes.${e.code}`, { defaultValue: e.message })}>{e.message}</Alert></div>;
}

interface GroupTotal { subtotal: number; fee: number | null; total: number; missing: number; ok: boolean; error: string | null; lead: number | null; freeMissing: number | null }

/** Client mirror of server totals for the chosen method; the server re-checks everything in the quote. */
function computeGroupTotals(groups: CartGroup[], choiceFor: (g: CartGroup) => Choice) {
  {
    const out: Record<string, GroupTotal> = {};
    for (const g of groups) {
      const c = choiceFor(g);
      const opt = g.options[c.method];
      const lineProblems = g.lines.some((l) => l.problems.length > 0);
      if (!opt.available) {
        out[g.seller.id] = { subtotal: g.subtotal_millimes, fee: null, total: g.subtotal_millimes, missing: 0, ok: false, error: opt.error ?? null, lead: null, freeMissing: null };
        continue;
      }
      const min = opt.min_order_millimes ?? 0;
      const missing = Math.max(0, min - g.subtotal_millimes);
      const fee = opt.fee_millimes ?? 0;
      const free = opt.free_threshold_millimes ?? null;
      out[g.seller.id] = {
        subtotal: g.subtotal_millimes, fee, total: g.subtotal_millimes + fee, missing, lead: opt.lead_time_days ?? null,
        ok: missing === 0 && !lineProblems, error: lineProblems ? "LINE_PROBLEMS" : missing ? "BELOW_SELLER_MINIMUM" : null,
        freeMissing: c.method === "DELIVERY" && free !== null && g.subtotal_millimes < free ? free - g.subtotal_millimes : null,
      };
    }
    return out;
  }
}

function GroupCard({ group: g, choice, totals, address, onChange }: { group: CartGroup; choice: Choice; totals?: GroupTotal; address?: Address; onChange: (p: Partial<Choice>) => void }) {
  const { t, i18n } = useTranslation();
  const setLine = useSetLine();
  const remove = useRemoveLine();
  const pct = totals && totals.missing > 0 && g.options[choice.method].min_order_millimes ? Math.round((g.subtotal_millimes / (g.options[choice.method].min_order_millimes ?? 1)) * 100) : 100;
  return (
    <Card as="article" className="p-0">
      <details open>
        <summary className="flex min-h-touch cursor-pointer flex-wrap items-center justify-between gap-2 p-4">
          <span className="flex items-center gap-2">
            <input type="checkbox" className="h-5 w-5" checked={choice.selected} onChange={(e) => onChange({ selected: e.target.checked })} onClick={(e) => e.stopPropagation()} aria-label={t("cart.select_group", { name: g.seller.name })} />
            <span className="font-bold text-navy">{g.seller.name}</span>
            <span className="text-sm text-navy-500">({t("cart.lines", { n: g.lines.length })})</span>
          </span>
          <Money value={totals?.total ?? g.subtotal_millimes} strong />
        </summary>
        <div className="flex flex-col gap-3 border-t border-navy-100 p-4">
          <ul className="flex flex-col divide-y divide-navy-100">
            {g.lines.map((l) => (
              <li key={l.offer_id} className="flex flex-col gap-2 py-2 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <p className="font-semibold text-navy">{productName(l.product, i18n.language)}</p>
                  <p className="text-xs text-navy-500">{packLabel(t, l.sale_unit, l.pieces_per_unit)} · <bdi>{l.sku}</bdi> · {t("cart.pieces", { n: l.pieces })}</p>
                  <p className="text-sm"><Money value={l.unit_price_millimes} /> × {l.qty} = <Money value={l.line_total_millimes} strong />{l.tier_min_qty && <Badge tone="ok">{t("cart.tier_applied", { qty: l.tier_min_qty })}</Badge>}</p>
                  {l.next_tier && <p className="text-xs text-navy-500">{t("cart.next_tier", { qty: l.next_tier.min_qty })} <Money value={l.next_tier.unit_price_millimes} /></p>}
                  {l.price_changed && <Alert tone="warn">{t("cart.price_changed")} <Money value={l.seen_unit_price_millimes} /> → <Money value={l.unit_price_millimes} /></Alert>}
                  {l.problems.map((p) => (
                    <p key={p} className="text-xs font-medium text-danger">⚠ {t(`codes.${p}`, { n: l.max_orderable_qty ?? 0, next: l.next_valid_qty })}
                      {p === "INSUFFICIENT_STOCK" && l.max_orderable_qty ? <Button variant="ghost" onClick={() => setLine.mutate({ offerId: l.offer_id, qty: l.max_orderable_qty! })}>{t("cart.use_qty", { n: l.max_orderable_qty })}</Button> : null}
                    </p>
                  ))}
                </div>
                <div className="flex items-end gap-2">
                  <QuantityStepper value={l.qty} min={l.min_qty} step={l.step_qty} max={l.available_qty} onChange={(q) => setLine.mutate({ offerId: l.offer_id, qty: q })} label={t("qty.label")} compact />
                  <Button variant="ghost" className="mb-5" onClick={() => remove.mutate(l.offer_id)} aria-label={t("cart.remove_line", { sku: l.sku })}>{t("cart.remove")}</Button>
                </div>
              </li>
            ))}
          </ul>
          <ErrorText error={setLine.error} />
          <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-semibold text-navy">{t("cart.method")}</legend>
            <label className="flex min-h-touch items-center gap-2 text-sm">
              <input type="radio" name={`m-${g.seller.id}`} checked={choice.method === "DELIVERY"} onChange={() => onChange({ method: "DELIVERY" })} />
              {t("cart.delivery")} {g.options.DELIVERY.available ? <>· <Money value={g.options.DELIVERY.fee_millimes} /> · {t("offer.lead_time", { n: g.options.DELIVERY.lead_time_days })}</> : <Badge tone="danger">{t(`codes.${g.options.DELIVERY.error}`)}</Badge>}
            </label>
            {choice.method === "DELIVERY" && address && <p className="ps-6 text-xs text-navy-500">📍 {address.label} — {address.line}, {address.city}</p>}
            <label className="flex min-h-touch items-center gap-2 text-sm">
              <input type="radio" name={`m-${g.seller.id}`} checked={choice.method === "PICKUP"} onChange={() => onChange({ method: "PICKUP" })} disabled={!g.options.PICKUP.available} />
              {t("cart.pickup")} {g.options.PICKUP.available ? <>· <Money value={0} /> · {g.seller.pickup_address}</> : <span className="text-navy-500">({t("codes.PICKUP_UNAVAILABLE")})</span>}
            </label>
            {choice.method === "DELIVERY" && !g.options.DELIVERY.available && g.options.PICKUP.available && <Alert tone="info">{t("cart.pickup_suggestion")}</Alert>}
          </fieldset>
          {totals && totals.missing > 0 && (
            <div>
              <div className="h-2 w-full overflow-hidden rounded bg-navy-100" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={t("cart.min_progress")}><div className="h-full bg-petrol" style={{ width: `${pct}%` }} /></div>
              <Alert tone="warn" action={<Link className="font-semibold underline" to={`/buy/catalog?seller=${g.seller.id}`}>{t("cart.see_products")}</Link>}>
                {t("cart.missing_for_seller", { amount: "" })}<Money value={totals.missing} />
              </Alert>
            </div>
          )}
          {totals?.freeMissing ? <p className="text-xs text-navy-500">{t("cart.free_delivery_in")} <Money value={totals.freeMissing} /></p> : null}
          <dl className="grid grid-cols-2 gap-1 text-sm">
            <dt className="text-navy-500">{t("cart.subtotal")}</dt><dd className="text-end"><Money value={g.subtotal_millimes} /></dd>
            <dt className="text-navy-500">{t("cart.fee")}</dt><dd className="text-end"><Money value={totals?.fee} /></dd>
            <dt className="font-semibold text-navy">{t("cart.group_total")}</dt><dd className="text-end"><Money value={totals?.total} strong /></dd>
          </dl>
        </div>
      </details>
    </Card>
  );
}
