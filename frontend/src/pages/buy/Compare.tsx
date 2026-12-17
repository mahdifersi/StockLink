import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import type { Address, Comparison } from "@/api/types";
import { Badge, Button, Card, EmptyState, Field, Input, Money, PageHeader, QueryState, Select } from "@/components/ui";
import { productName } from "@/lib/format";

import { AddToCart, packLabel } from "./OfferCard";

export function ComparePage() {
  const { t, i18n } = useTranslation();
  const { productId } = useParams();
  const [params, setParams] = useSearchParams();
  const need = params.get("need") ?? "";
  const method = params.get("method") ?? "";
  const addressId = params.get("address") ?? "";
  const [text, setText] = useState(need);
  const addresses = useQuery({ queryKey: ["addresses"], queryFn: () => api.get<Address[]>("/api/v1/organization/addresses") });
  const q = useQuery({
    queryKey: ["compare", productId, need, method, addressId],
    queryFn: () => api.get<Comparison>("/api/v1/products/{product_id}/offers", { product_id: productId }, { need_pieces: need || undefined, method: method || undefined, address_id: addressId || undefined }),
  });
  const update = (k: string, v: string) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n, { replace: true }); };
  return (
    <div>
      <PageHeader title={q.data ? t("compare.title", { name: productName(q.data.product, i18n.language) }) : t("compare.title_short")} subtitle={q.data?.product.variant} />
      <Card className="mb-4">
        <form className="grid gap-3 sm:grid-cols-4 sm:items-end" onSubmit={(e) => { e.preventDefault(); update("need", text.replace(/\D/g, "")); }}>
          <Field label={t("compare.need")} htmlFor="need" hint={t("compare.need_hint")}><Input id="need" inputMode="numeric" value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <Field label={t("compare.method")} htmlFor="method">
            <Select id="method" value={method} onChange={(e) => update("method", e.target.value)}>
              <option value="">{t("compare.method_delivery_default")}</option>
              <option value="PICKUP">{t("cart.pickup")}</option>
            </Select>
          </Field>
          <Field label={t("compare.address")} htmlFor="addr">
            <Select id="addr" value={addressId} onChange={(e) => update("address", e.target.value)} disabled={method === "PICKUP"}>
              <option value="">{t("compare.address_default")}</option>
              {(addresses.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.label} — {a.city}</option>)}
            </Select>
          </Field>
          <Button type="submit">{t("compare.compute")}</Button>
        </form>
      </Card>
      <QueryState query={q} empty={q.data && q.data.offers.length === 0 ? <EmptyState title={t("compare.empty")} /> : undefined}>
        {q.data && (
          <>
            <p className="mb-2 text-sm text-navy-500">{t("compare.explain")}</p>
            <div className="grid gap-3 lg:hidden">
              {q.data.offers.map((o) => <CompareCard key={o.id} row={o} best={q.data!.best} need={q.data!.need_pieces} />)}
            </div>
            <Card className="hidden overflow-x-auto p-0 lg:block">
              <table className="w-full text-sm">
                <caption className="sr-only">{t("compare.title_short")}</caption>
                <thead className="bg-canvas text-xs uppercase text-navy-500">
                  <tr>
                    <th className="p-2 text-start">{t("compare.col_seller")}</th><th className="p-2 text-start">{t("offer.packaging")}</th>
                    <th className="p-2 text-end">{t("offer.lot_price")}</th><th className="p-2 text-end">{t("offer.per_piece")}</th>
                    <th className="p-2 text-end">{t("compare.col_lots")}</th><th className="p-2 text-end">{t("compare.col_surplus")}</th>
                    <th className="p-2 text-end">{t("compare.col_goods")}</th><th className="p-2 text-end">{t("compare.col_fee")}</th>
                    <th className="p-2 text-start">{t("compare.col_status")}</th><th className="p-2" />
                  </tr>
                </thead>
                <tbody>
                  {q.data.offers.map((o) => (
                    <tr key={o.id} className="border-t border-navy-100 align-top">
                      <td className="p-2 font-semibold">{o.seller.name}<BestBadges id={o.id} best={q.data!.best} /></td>
                      <td className="p-2">{packLabel(t, o.sale_unit, o.pieces_per_unit)}<div className="text-xs text-navy-500">{t("offer.min_step", { min: o.min_qty, step: o.step_qty })}</div></td>
                      <td className="p-2 text-end"><Money value={o.proposal?.unit_price_millimes ?? o.base_price_millimes} /></td>
                      <td className="p-2 text-end"><Money value={o.proposal?.per_piece_millimes ?? o.per_piece_millimes} /></td>
                      <td className="p-2 text-end tabular-nums">{o.proposal ? `${o.proposal.lots} (${o.proposal.pieces_delivered})` : "—"}</td>
                      <td className="p-2 text-end tabular-nums">{o.proposal?.surplus_pieces ?? "—"}</td>
                      <td className="p-2 text-end"><Money value={o.proposal?.goods_millimes} strong /></td>
                      <td className="p-2 text-end">{o.delivery.available ? <Money value={o.delivery.fee_millimes} /> : t(`codes.${o.delivery.error}`)}</td>
                      <td className="p-2"><StatusCell row={o} /></td>
                      <td className="p-2"><Link className="text-petrol underline" to={`/buy/offers/${o.id}`}>{t("compare.see")}</Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            {!q.data.need_pieces && <p className="mt-2 text-sm text-navy-500">{t("compare.enter_need")}</p>}
          </>
        )}
      </QueryState>
    </div>
  );
}

function BestBadges({ id, best }: { id: string; best: Comparison["best"] }) {
  const { t } = useTranslation();
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {best.per_piece === id && <Badge tone="ok">{t("compare.best_piece")}</Badge>}
      {best.goods_amount === id && <Badge tone="ok">{t("compare.best_amount")}</Badge>}
      {best.total_with_fees === id && <Badge tone="info">{t("compare.best_total")}</Badge>}
    </div>
  );
}

function StatusCell({ row }: { row: Comparison["offers"][number] }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1 text-xs">
      {row.available_for_need ? <Badge tone="ok">{t("compare.available")}</Badge> : <Badge tone="danger">{t("compare.not_available")}</Badge>}
      {(row.delivery.missing_for_minimum_millimes ?? 0) > 0 && <span className="text-warn">{t("cart.missing_for_seller", { amount: "" })}<Money value={row.delivery.missing_for_minimum_millimes} /></span>}
    </div>
  );
}

function CompareCard({ row, best, need }: { row: Comparison["offers"][number]; best: Comparison["best"]; need: number | null }) {
  const { t } = useTranslation();
  return (
    <Card as="article" className="flex flex-col gap-2">
      <div className="flex items-start justify-between gap-2">
        <div><p className="font-semibold text-navy">{row.seller.name}</p><p className="text-sm text-navy-500">{packLabel(t, row.sale_unit, row.pieces_per_unit)}</p></div>
        <BestBadges id={row.id} best={best} />
      </div>
      <dl className="grid grid-cols-2 gap-1 text-sm">
        <dt className="text-navy-500">{t("offer.per_piece")}</dt><dd className="text-end"><Money value={row.proposal?.per_piece_millimes ?? row.per_piece_millimes} /></dd>
        {need && row.proposal && <>
          <dt className="text-navy-500">{t("compare.col_lots")}</dt><dd className="text-end tabular-nums">{row.proposal.lots} · {t("compare.pieces", { n: row.proposal.pieces_delivered })}</dd>
          <dt className="text-navy-500">{t("compare.col_surplus")}</dt><dd className="text-end tabular-nums">{row.proposal.surplus_pieces}</dd>
          <dt className="text-navy-500">{t("compare.col_goods")}</dt><dd className="text-end"><Money value={row.proposal.goods_millimes} strong /></dd>
        </>}
        <dt className="text-navy-500">{t("compare.col_fee")}</dt><dd className="text-end">{row.delivery.available ? <Money value={row.delivery.fee_millimes} /> : t(`codes.${row.delivery.error}`)}</dd>
      </dl>
      <StatusCell row={row} />
      {row.available_for_need && <AddToCart offer={row} compact initialQty={row.proposal?.lots} />}
    </Card>
  );
}
