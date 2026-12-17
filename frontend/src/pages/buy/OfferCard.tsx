import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { ApiError } from "@/api/client";
import type { Offer } from "@/api/types";
import { QuantityStepper } from "@/components/QuantityStepper";
import { Alert, Badge, Button, Card, Money } from "@/components/ui";
import { productName } from "@/lib/format";

import { useSetLine } from "./cartApi";

export function packLabel(t: (k: string, o?: Record<string, unknown>) => string, saleUnit: string, pieces: number) {
  return t("offer.pack", { unit: t(`units.${saleUnit}`), n: pieces });
}

export function AddToCart({ offer, compact, initialQty }: { offer: Offer; compact?: boolean; initialQty?: number }) {
  const { t } = useTranslation();
  const [qty, setQty] = useState(initialQty ?? offer.min_qty);
  const setLine = useSetLine();
  const [suggest, setSuggest] = useState<number | null>(null);
  const [added, setAdded] = useState(false);
  const add = (q: number) => {
    setSuggest(null);
    setAdded(false);
    setLine.mutate({ offerId: offer.id, qty: q }, {
      onSuccess: () => setAdded(true),
      onError: (e) => {
        if (e instanceof ApiError && e.code === "INSUFFICIENT_STOCK") setSuggest((e.details?.suggested_qty as number) ?? null);
      },
    });
  };
  const err = setLine.error as ApiError | null;
  const soldOut = !offer.in_stock;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-end gap-2">
        <QuantityStepper value={qty} min={offer.min_qty} step={offer.step_qty} max={offer.available_qty} onChange={setQty} label={t("qty.label")} compact={compact} />
        <Button onClick={() => add(qty)} loading={setLine.isPending} disabled={soldOut} className="mb-5">{t("cart.add")}</Button>
      </div>
      {added && <p role="status" className="text-xs font-medium text-ok">✓ {t("cart.added")} · <Link className="underline" to="/buy/cart">{t("cart.view")}</Link></p>}
      {err && err.code !== "INSUFFICIENT_STOCK" && <Alert tone="danger">{err.message}</Alert>}
      {err?.code === "INSUFFICIENT_STOCK" && (
        <Alert tone="warn" action={suggest ? <Button variant="secondary" onClick={() => { setQty(suggest); add(suggest); }}>{t("cart.add_n", { n: suggest })}</Button> : undefined}>
          {err.message}{suggest ? ` ${t("cart.suggest", { n: suggest })}` : ""}
        </Alert>
      )}
    </div>
  );
}

export function OfferCard({ offer, backTo }: { offer: Offer; backTo: string }) {
  const { t, i18n } = useTranslation();
  const name = productName(offer.product, i18n.language);
  return (
    <Card as="article" className="flex flex-col gap-2">
      <div>
        <h3 className="font-semibold text-navy">
          <Link to={`/buy/offers/${offer.id}`} state={{ backTo }} className="hover:underline">{name}</Link>
          {i18n.language === "ar" && !offer.product.name_ar && <span className="ms-1 text-xs font-normal text-navy-500">({t("offer.fr_only")})</span>}
        </h3>
        <p className="text-sm text-navy-500">{offer.product.variant} · {packLabel(t, offer.sale_unit, offer.pieces_per_unit)}</p>
      </div>
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-xl font-bold text-navy"><Money value={offer.base_price_millimes} /> <span className="text-xs font-normal text-navy-500">/ {t(`units.${offer.sale_unit}`)}</span></p>
        <p className="text-sm text-navy-500">{t("offer.per_piece")} <Money value={offer.per_piece_millimes} /></p>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-navy-700">
        <span>🏬 <Link className="underline" to={`/buy/catalog?seller=${offer.seller.id}`}>{offer.seller.name}</Link></span>
        <span>⏱ {t("offer.lead_time", { n: offer.lead_time_days })}</span>
        {offer.next_tier && <span>⬇ {t("offer.next_tier", { qty: offer.next_tier.min_qty })} <Money value={offer.next_tier.unit_price_millimes} /></span>}
        <span>{t("offer.min_step", { min: offer.min_qty, step: offer.step_qty })}</span>
      </div>
      <div>{offer.in_stock ? <Badge tone="ok">{t("offer.available", { n: offer.available_qty })}</Badge> : <Badge tone="danger">{t("offer.unavailable")}</Badge>}</div>
      <AddToCart offer={offer} compact />
    </Card>
  );
}
