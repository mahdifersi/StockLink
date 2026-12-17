import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useParams } from "react-router-dom";

import { api } from "@/api/client";
import type { Offer } from "@/api/types";
import { QuantityStepper } from "@/components/QuantityStepper";
import { Alert, Badge, Button, Card, Money, PageHeader, QueryState } from "@/components/ui";
import { productName } from "@/lib/format";

import { AddToCart, packLabel } from "./OfferCard";

export function OfferDetailPage() {
  const { t, i18n } = useTranslation();
  const { id } = useParams();
  const location = useLocation();
  const backTo = (location.state as { backTo?: string } | null)?.backTo ?? "/buy/catalog";
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["offer", id], queryFn: () => api.get<Offer>("/api/v1/offers/{offer_id}", { offer_id: id }) });
  const fav = useMutation({
    mutationFn: (on: boolean) => on ? api.post("/api/v1/favorites", { offer_id: id }) : api.del("/api/v1/favorites/{offer_id}", { offer_id: id }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["offer", id] }); void qc.invalidateQueries({ queryKey: ["favorites"] }); },
  });
  const [simQty, setSimQty] = useState<number | null>(null);
  return (
    <div className="pb-24">
      <Link to={backTo} className="mb-3 inline-flex min-h-touch items-center text-sm font-semibold text-petrol">← {t("offer.back")}</Link>
      <QueryState query={q}>
        {q.data && (() => {
          const o = q.data;
          const qty = simQty ?? o.min_qty;
          const tiers = o.tiers ?? [];
          const unit = [...tiers].reverse().find((tr) => qty >= tr.min_qty)?.unit_price_millimes ?? o.base_price_millimes ?? 0;
          return (
            <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
              <div className="flex flex-col gap-4">
                <PageHeader title={productName(o.product, i18n.language)} subtitle={<>{o.product.brand && `${o.product.brand} · `}{o.product.variant} · {packLabel(t, o.sale_unit, o.pieces_per_unit)}</>}
                  actions={<Button variant="secondary" loading={fav.isPending} onClick={() => fav.mutate(!o.is_favorite)} aria-pressed={!!o.is_favorite}>{o.is_favorite ? "★ " + t("offer.unfavorite") : "☆ " + t("offer.favorite")}</Button>} />
                {o.product.photo_url && <img src={o.product.photo_url} alt={productName(o.product, i18n.language)} className="max-h-64 rounded-xl border border-navy-100 bg-white object-contain" />}
                <Card>
                  <dl className="grid grid-cols-2 gap-2 text-sm">
                    <dt className="text-navy-500">{t("offer.seller")}</dt><dd><Link className="font-semibold text-petrol underline" to={`/buy/catalog?seller=${o.seller.id}`}>{o.seller.name}</Link></dd>
                    <dt className="text-navy-500">SKU</dt><dd><bdi>{o.sku}</bdi></dd>
                    {o.product.gtin && <><dt className="text-navy-500">GTIN</dt><dd><bdi>{o.product.gtin}</bdi></dd></>}
                    <dt className="text-navy-500">{t("offer.packaging")}</dt><dd>{packLabel(t, o.sale_unit, o.pieces_per_unit)}</dd>
                    <dt className="text-navy-500">{t("offer.rules")}</dt><dd>{t("offer.min_step", { min: o.min_qty, step: o.step_qty })}</dd>
                    <dt className="text-navy-500">{t("offer.lead")}</dt><dd>{t("offer.lead_time", { n: o.lead_time_days })}</dd>
                    <dt className="text-navy-500">{t("offer.availability")}</dt><dd>{o.in_stock ? <Badge tone="ok">{t("offer.available", { n: o.available_qty })}</Badge> : <Badge tone="danger">{t("offer.unavailable")}</Badge>}</dd>
                    {o.delivery && <><dt className="text-navy-500">{t("offer.delivery_to_me")}</dt><dd>{o.delivery.available ? <>{t("offer.delivery_fee")} <Money value={o.delivery.fee_millimes} /> · {t("offer.seller_min")} <Money value={o.delivery.min_order_millimes} /></> : <Badge tone="warn">{t(`codes.${o.delivery.error}`)}</Badge>}</dd></>}
                    {o.seller.pickup_enabled && <><dt className="text-navy-500">{t("offer.pickup")}</dt><dd>{o.seller.pickup_address}</dd></>}
                  </dl>
                </Card>
                <Card>
                  <h2 className="mb-2 font-bold text-navy">{t("offer.tiers")}</h2>
                  <table className="w-full text-sm">
                    <thead><tr className="text-xs text-navy-500"><th className="py-1 text-start">{t("offer.from_qty")}</th><th className="py-1 text-end">{t("offer.lot_price")}</th><th className="py-1 text-end">{t("offer.per_piece")}</th></tr></thead>
                    <tbody>
                      <tr className="border-t border-navy-100"><td className="py-1">{o.min_qty}</td><td className="py-1 text-end"><Money value={o.base_price_millimes} /></td><td className="py-1 text-end"><Money value={o.per_piece_millimes} /></td></tr>
                      {tiers.map((tr) => <tr key={tr.min_qty} className="border-t border-navy-100"><td className="py-1">{tr.min_qty}</td><td className="py-1 text-end"><Money value={tr.unit_price_millimes} /></td><td className="py-1 text-end"><Money value={Math.round(tr.unit_price_millimes / o.pieces_per_unit)} /></td></tr>)}
                    </tbody>
                  </table>
                  <div className="mt-3 flex flex-wrap items-end gap-4">
                    <QuantityStepper value={qty} min={o.min_qty} step={o.step_qty} onChange={setSimQty} label={t("offer.simulate")} />
                    <p className="mb-5 text-sm">{t("offer.subtotal")} <Money value={unit * qty} strong /> · {t("offer.pieces_total", { n: qty * o.pieces_per_unit })}</p>
                  </div>
                </Card>
                {(o.comparable_count ?? 0) > 0 && <Alert tone="info" action={<Link className="font-semibold underline" to={`/buy/compare/${o.product.id}`}>{t("offer.compare")}</Link>}>{t("offer.comparable", { n: o.comparable_count })}</Alert>}
              </div>
              <div className="fixed inset-x-0 bottom-14 z-10 border-t border-navy-100 bg-white p-3 lg:static lg:bottom-auto lg:rounded-xl lg:border">
                <p className="mb-2 text-sm text-navy-500">{t("offer.add_title")}</p>
                <AddToCart offer={o} />
              </div>
            </div>
          );
        })()}
      </QueryState>
    </div>
  );
}
