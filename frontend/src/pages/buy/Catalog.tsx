import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import type { Address, Offer, Page } from "@/api/types";
import { Button, Card, EmptyState, Field, Input, Money, PageHeader, Pagination, QueryState, Select } from "@/components/ui";
import { formatAmount, parseTND, productName } from "@/lib/format";
import { useCategories } from "@/lib/reference";

import { AddToCart, OfferCard, packLabel } from "./OfferCard";

const KEYS = ["q", "category", "available", "seller", "near", "price_min", "price_max", "pieces_per_unit", "sort", "page"] as const;

export function CatalogPage() {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const cats = useCategories();
  const addresses = useQuery({ queryKey: ["addresses"], queryFn: () => api.get<Address[]>("/api/v1/organization/addresses") });
  const def = addresses.data?.find((a) => a.is_default) ?? addresses.data?.[0];
  const [q, setQ] = useState(params.get("q") ?? "");
  useEffect(() => setQ(params.get("q") ?? ""), [params]);
  const query: Record<string, string> = {};
  for (const k of KEYS) { const v = params.get(k); if (v) query[k] = v; }
  if (query.near && def) { query.governorate = def.governorate; query.city = def.city; query.include_pickup = query.near === "pickup" ? "1" : ""; }
  delete query.near;
  const offers = useQuery({ queryKey: ["offers", query], queryFn: () => api.get<Page<Offer>>("/api/v1/offers", {}, { page_size: 24, ...query }), placeholderData: keepPreviousData });
  const set = (k: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    if (k !== "page") next.delete("page");
    setParams(next);
  };
  const backTo = location.pathname + location.search;
  const [view, setView] = useState<"cards" | "table">("cards");
  return (
    <div>
      <PageHeader title={t("catalog.title")} subtitle={offers.data ? t("catalog.count", { n: offers.data.count }) : undefined} />
      <form role="search" onSubmit={(e) => { e.preventDefault(); set("q", q.trim() || null); }} className="mb-3 flex gap-2">
        <label htmlFor="catalog-q" className="sr-only">{t("catalog.search")}</label>
        <Input id="catalog-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("catalog.search_placeholder")} />
        <Button type="submit">{t("catalog.search")}</Button>
      </form>
      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <aside aria-label={t("catalog.filters")}>
          <details className="rounded-xl border border-navy-100 bg-white p-3" open={typeof window !== "undefined" && window.innerWidth >= 1024}>
            <summary className="min-h-touch cursor-pointer font-semibold text-navy">{t("catalog.filters")}</summary>
            <div className="mt-2 flex flex-col gap-3">
              <Field label={t("catalog.delivery")} htmlFor="f-near">
                <Select id="f-near" value={params.get("near") ?? ""} onChange={(e) => set("near", e.target.value || null)} disabled={!def}>
                  <option value="">{t("catalog.delivery_any")}</option>
                  <option value="1">{t("catalog.delivery_mine", { city: def?.city ?? "" })}</option>
                  <option value="pickup">{t("catalog.delivery_or_pickup")}</option>
                </Select>
              </Field>
              <Field label={t("catalog.category")} htmlFor="f-cat">
                <Select id="f-cat" value={params.get("category") ?? ""} onChange={(e) => set("category", e.target.value || null)}>
                  <option value="">{t("catalog.all")}</option>
                  {(cats.data ?? []).map((c) => <option key={c.code} value={c.code}>{c.parent ? "— " : ""}{i18n.language === "ar" && c.name_ar ? c.name_ar : c.name_fr}</option>)}
                </Select>
              </Field>
              <label className="flex min-h-touch items-center gap-2 text-sm text-navy">
                <input type="checkbox" className="h-5 w-5" checked={params.get("available") === "1"} onChange={(e) => set("available", e.target.checked ? "1" : null)} />
                {t("catalog.available_only")}
              </label>
              <div className="grid grid-cols-2 gap-2">
                <PriceFilter id="f-pmin" label={t("catalog.price_min")} value={params.get("price_min")} onChange={(v) => set("price_min", v)} />
                <PriceFilter id="f-pmax" label={t("catalog.price_max")} value={params.get("price_max")} onChange={(v) => set("price_max", v)} />
              </div>
              <Field label={t("catalog.pieces")} htmlFor="f-pieces">
                <Input id="f-pieces" inputMode="numeric" defaultValue={params.get("pieces_per_unit") ?? ""} onBlur={(e) => set("pieces_per_unit", e.target.value.replace(/\D/g, "") || null)} />
              </Field>
              {params.get("seller") && <Button variant="secondary" onClick={() => set("seller", null)}>{t("catalog.clear_seller")}</Button>}
              <Button variant="ghost" onClick={() => setParams(new URLSearchParams())}>{t("catalog.reset")}</Button>
            </div>
          </details>
        </aside>
        <div>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm text-navy">
              {t("catalog.sort")}
              <Select value={params.get("sort") ?? "name"} onChange={(e) => set("sort", e.target.value)} className="w-auto">
                <option value="name">{t("catalog.sort_name")}</option>
                <option value="price_asc">{t("catalog.sort_price_asc")}</option>
                <option value="price_desc">{t("catalog.sort_price_desc")}</option>
                <option value="newest">{t("catalog.sort_newest")}</option>
              </Select>
            </label>
            <div className="hidden gap-1 lg:flex" role="group" aria-label={t("catalog.view")}>
              <Button variant={view === "cards" ? "primary" : "secondary"} onClick={() => setView("cards")} aria-pressed={view === "cards"}>{t("catalog.view_cards")}</Button>
              <Button variant={view === "table" ? "primary" : "secondary"} onClick={() => setView("table")} aria-pressed={view === "table"}>{t("catalog.view_table")}</Button>
            </div>
          </div>
          <QueryState query={offers} empty={offers.data && offers.data.count === 0 ? <EmptyState title={t("catalog.empty")}>{t("catalog.empty_help")}</EmptyState> : undefined}>
            {view === "table" ? (
              <Card className="overflow-x-auto p-0">
                <table className="w-full text-sm">
                  <caption className="sr-only">{t("catalog.title")}</caption>
                  <thead className="bg-canvas text-start text-xs uppercase text-navy-500">
                    <tr><th className="p-2 text-start">{t("catalog.col_product")}</th><th className="p-2 text-start">{t("catalog.col_seller")}</th><th className="p-2 text-end">{t("catalog.col_lot")}</th><th className="p-2 text-end">{t("offer.per_piece")}</th><th className="p-2">{t("catalog.col_stock")}</th><th className="p-2">{t("catalog.col_add")}</th></tr>
                  </thead>
                  <tbody>
                    {offers.data?.results.map((o) => (
                      <tr key={o.id} className="border-t border-navy-100 align-top">
                        <td className="p-2"><Link className="font-semibold text-navy hover:underline" to={`/buy/offers/${o.id}`}>{productName(o.product, i18n.language)}</Link><div className="text-xs text-navy-500">{packLabel(t, o.sale_unit, o.pieces_per_unit)} · <bdi>{o.sku}</bdi></div></td>
                        <td className="p-2">{o.seller.name}</td>
                        <td className="p-2 text-end"><Money value={o.base_price_millimes} strong /></td>
                        <td className="p-2 text-end"><Money value={o.per_piece_millimes} /></td>
                        <td className="p-2 tabular-nums">{o.in_stock ? o.available_qty : t("offer.unavailable")}</td>
                        <td className="p-2"><AddToCart offer={o} compact /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {offers.data?.results.map((o) => <OfferCard key={o.id} offer={o} backTo={backTo} />)}
              </div>
            )}
            {offers.data && <Pagination page={offers.data.page} numPages={offers.data.num_pages} onPage={(p) => set("page", String(p))} />}
          </QueryState>
        </div>
      </div>
    </div>
  );
}

function PriceFilter({ id, label, value, onChange }: { id: string; label: string; value: string | null; onChange: (v: string | null) => void }) {
  const [text, setText] = useState(value ? formatAmount(Number(value)) : "");
  return (
    <Field label={label} htmlFor={id}>
      <Input id={id} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => { const m = parseTND(text); onChange(m === null ? null : String(m)); }} />
    </Field>
  );
}
