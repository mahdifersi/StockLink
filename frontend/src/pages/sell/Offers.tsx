import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, ApiError, fileUrl } from "@/api/client";
import type { Offer, Page, Product, Tier } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, EmptyState, ErrorText, Field, Input, Money, PageHeader, Pagination, QueryState, Select, Tabs } from "@/components/ui";
import { formatAmount, parseTND, productName } from "@/lib/format";
import { PRODUCT_TONE } from "@/lib/labels";
import { useCategories } from "@/lib/reference";
import { useSession } from "@/lib/session";
import { packLabel } from "@/pages/buy/OfferCard";

const UNITS = ["UNIT", "PACK", "CARTON", "BAG", "CRATE"];

export function SellerOffersPage() {
  const { t, i18n } = useTranslation();
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "active";
  const page = Number(params.get("page") ?? "1");
  const q = params.get("q") ?? "";
  const query = useQuery({ queryKey: ["seller-offers", status, page, q], queryFn: () => api.get<Page<Offer>>("/api/v1/seller/offers", {}, { status, page, q }), placeholderData: keepPreviousData });
  return (
    <div>
      <PageHeader title={t("sell_offers.title")} actions={
        <div className="flex flex-wrap gap-2">
          {can("catalog.edit") && <Link to="/sell/offers/new" className="rounded-lg bg-petrol px-4 py-2 font-semibold text-white">{t("sell_offers.new")}</Link>}
          {can("imports") && <Link to="/sell/offers/import" className="rounded-lg border border-navy-100 bg-white px-4 py-2 font-semibold">{t("sell_offers.import")}</Link>}
          {can("imports") && <a href={fileUrl("/api/v1/seller/offers/export.csv")} className="rounded-lg border border-navy-100 bg-white px-4 py-2 font-semibold">{t("sell_offers.export")}</a>}
        </div>
      } />
      <Tabs label={t("sell_offers.filter")} value={status} onChange={(v) => setParams({ status: v })} options={["active", "published", "unpublished", "low_stock", "archived", "all"].map((v) => ({ value: v, label: t(`sell_offers.status.${v}`) }))} />
      <form className="mb-3 flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); setParams({ status, q: String(new FormData(e.currentTarget).get("q") ?? "") }); }}>
        <label htmlFor="so-q" className="sr-only">{t("sell_offers.search")}</label>
        <Input id="so-q" name="q" defaultValue={q} placeholder={t("sell_offers.search")} />
        <Button type="submit" variant="secondary">{t("common.search")}</Button>
      </form>
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("sell_offers.empty")} /> : undefined}>
        <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-canvas text-xs text-navy-500"><tr>
              <th className="p-2 text-start">{t("offer.product")}</th><th className="p-2 text-start">SKU</th><th className="p-2 text-start">{t("catalog.col_lot")}</th>
              <th className="p-2 text-end">{t("sell_offers.price")}</th><th className="p-2 text-end">{t("stock.available")}</th><th className="p-2">{t("sell_offers.state")}</th>
            </tr></thead>
            <tbody className="divide-y divide-navy-100">
              {query.data?.results.map((o) => (
                <tr key={o.id}>
                  <td className="p-2"><Link className="font-medium text-petrol underline" to={`/sell/offers/${o.id}`}>{productName(o.product, i18n.language)}</Link> <span className="text-navy-500">{o.product.variant}</span>{o.product.status !== "APPROVED" && <> <Badge tone={PRODUCT_TONE[o.product.status]}>{t(`product_status.${o.product.status}`)}</Badge></>}</td>
                  <td className="p-2"><bdi>{o.sku}</bdi></td>
                  <td className="p-2">{packLabel(t, o.sale_unit, o.pieces_per_unit)} · {t("offer.min_step", { min: o.min_qty, step: o.step_qty })}</td>
                  <td className="p-2 text-end">{o.base_price_millimes !== undefined ? <Money value={o.base_price_millimes} /> : "—"}{o.tiers && o.tiers.length > 0 && <span className="block text-xs text-navy-500">{t("sell_offers.tiers_n", { n: o.tiers.length })}</span>}</td>
                  <td className="p-2 text-end tabular-nums">{o.available_qty}{o.low_stock && <span className="ms-1"><Badge tone="warn">{t("stock.low")}</Badge></span>}</td>
                  <td className="p-2">{o.archived ? <Badge>{t("sell_offers.status.archived")}</Badge> : o.is_published ? <Badge tone="ok">{t("sell_offers.status.published")}</Badge> : <Badge tone="warn">{t("sell_offers.status.unpublished")}</Badge>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={(p) => setParams({ status, q, page: String(p) })} />
      </QueryState>
    </div>
  );
}

interface TierRow { min_qty: string; price: string }
interface OfferForm { sku: string; sale_unit: string; pieces_per_unit: string; min_qty: string; step_qty: string; price: string; tiers: TierRow[]; low_stock_threshold: string; lead_time_days: string; physical_qty: string; is_published: boolean }

function toForm(o?: Offer): OfferForm {
  return {
    sku: o?.sku ?? "", sale_unit: o?.sale_unit ?? "CARTON", pieces_per_unit: String(o?.pieces_per_unit ?? 1), min_qty: String(o?.min_qty ?? 1), step_qty: String(o?.step_qty ?? 1),
    price: o?.base_price_millimes ? formatAmount(o.base_price_millimes).replace(/\s/g, "") : "",
    tiers: (o?.tiers ?? []).map((t: Tier) => ({ min_qty: String(t.min_qty), price: formatAmount(t.unit_price_millimes).replace(/\s/g, "") })),
    low_stock_threshold: String(o?.low_stock_threshold ?? 0), lead_time_days: String(o?.lead_time_days ?? 1), physical_qty: "0", is_published: o?.is_published ?? false,
  };
}

/** Client checks mirror the server rules so errors show early; the server stays authoritative. */
function validate(f: OfferForm, t: (k: string, o?: Record<string, unknown>) => string): { errors: Record<string, string>; body?: Record<string, unknown> } {
  const errors: Record<string, string> = {};
  const int = (k: keyof OfferForm, min = 0) => { const v = Number(f[k]); if (!Number.isInteger(v) || v < min) errors[k] = t("validation.int_min", { min }); return v; };
  const ppu = int("pieces_per_unit", 1), min = int("min_qty", 1), step = int("step_qty", 1);
  const base = parseTND(f.price);
  if (!base || base <= 0) errors.price = t("validation.amount");
  const tiers: Tier[] = [];
  f.tiers.forEach((row, i) => {
    const q = Number(row.min_qty); const p = parseTND(row.price);
    if (!Number.isInteger(q) || q <= min || (q - min) % step !== 0) errors[`tier_${i}`] = t("validation.tier_qty");
    else if (!p || p <= 0) errors[`tier_${i}`] = t("validation.amount");
    else tiers.push({ min_qty: q, unit_price_millimes: p });
  });
  tiers.forEach((tier, i) => {
    const prev = tiers[i - 1];
    if (prev && tier.min_qty <= prev.min_qty) errors[`tier_${i}`] = t("validation.tier_order");
    if (prev && tier.unit_price_millimes >= prev.unit_price_millimes) errors[`tier_${i}`] = t("validation.tier_price");
  });
  const first = tiers[0];
  if (first && base && first.unit_price_millimes >= base) errors.tier_0 = t("validation.tier_price");
  const body = { sale_unit: f.sale_unit, pieces_per_unit: ppu, min_qty: min, step_qty: step, base_price_millimes: base, tiers, low_stock_threshold: Number(f.low_stock_threshold) || 0, lead_time_days: Number(f.lead_time_days) || 0, is_published: f.is_published };
  return Object.keys(errors).length ? { errors } : { errors, body };
}

export function OfferEditorPage() {
  const { id } = useParams();
  const isNew = !id;
  const q = useQuery({ queryKey: ["seller-offer", id], queryFn: () => api.get<Offer>("/api/v1/seller/offers/{offer_id}", { offer_id: id }), enabled: !isNew });
  if (isNew) return <OfferEditor />;
  return <QueryState query={q}>{q.data && <OfferEditor key={`${q.data.id}-${q.data.version}`} offer={q.data} />}</QueryState>;
}

function OfferEditor({ offer }: { offer?: Offer }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { can } = useSession();
  const [form, setForm] = useState<OfferForm>(() => toForm(offer));
  const [product, setProduct] = useState<Product | null>(offer?.product ?? null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [archiveOpen, setArchiveOpen] = useState(false);
  const canPrice = can("prices.edit");
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => offer
      ? api.patch<Offer>("/api/v1/seller/offers/{offer_id}", { ...body, version: offer.version }, { offer_id: offer.id })
      : api.post<Offer>("/api/v1/seller/offers", { ...body, product_id: product?.id, sku: form.sku, physical_qty: Number(form.physical_qty) || 0 }),
    onSuccess: (o) => { void qc.invalidateQueries({ queryKey: ["seller-offers"] }); qc.setQueryData(["seller-offer", o.id], o); navigate(`/sell/offers/${o.id}`, { replace: true }); },
    onError: (e: ApiError) => { if (e.code === "VERSION_CONFLICT") void qc.invalidateQueries({ queryKey: ["seller-offer", offer?.id] }); },
  });
  const archive = useMutation({
    mutationFn: () => api.post("/api/v1/seller/offers/{offer_id}/archive", {}, { offer_id: offer?.id }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["seller-offers"] }); navigate("/sell/offers"); },
  });
  const submit = () => {
    const { errors: e, body } = validate(form, t);
    if (!offer && !product) e.product = t("validation.required");
    if (!offer && !/^[A-Za-z0-9][A-Za-z0-9\-_.]{0,63}$/.test(form.sku)) e.sku = t("validation.sku");
    setErrors(e);
    if (!body || Object.keys(e).length) return;
    if (!canPrice) { delete body.base_price_millimes; delete body.tiers; }
    if (offer?.has_history) { delete body.sale_unit; delete body.pieces_per_unit; }
    save.mutate(body);
  };
  const set = (k: keyof OfferForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const packLocked = !!offer?.has_history;
  const preview = parseTND(form.price);
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <PageHeader title={offer ? `${productName(offer.product, i18n.language)} · ${offer.sku}` : t("sell_offers.new")} actions={offer && <Link to="/sell/stock" className="text-sm font-semibold text-petrol underline">{t("sell_offers.manage_stock")}</Link>} />
      {save.error?.code === "VERSION_CONFLICT" && <Alert tone="warn" title={t("codes.VERSION_CONFLICT")}>{t("sell_offers.conflict")}</Alert>}
      {!offer && <ProductPicker value={product} onChange={setProduct} error={errors.product} />}
      <Card>
        <h2 className="mb-2 font-bold text-navy">{t("sell_offers.pack")}</h2>
        {packLocked && <p className="mb-2 text-xs text-navy-500">{t("sell_offers.pack_locked")}</p>}
        <div className="grid gap-2 sm:grid-cols-2">
          {!offer && <Field label="SKU" htmlFor="sku" error={errors.sku} hint={t("sell_offers.sku_help")}><Input id="sku" value={form.sku} onChange={set("sku")} dir="ltr" /></Field>}
          <Field label={t("sell_offers.sale_unit")} htmlFor="unit"><Select id="unit" value={form.sale_unit} onChange={set("sale_unit")} disabled={packLocked}>{UNITS.map((u) => <option key={u} value={u}>{t(`units.${u}`)}</option>)}</Select></Field>
          <Field label={t("sell_offers.pieces_per_unit")} htmlFor="ppu" error={errors.pieces_per_unit}><Input id="ppu" type="number" min={1} value={form.pieces_per_unit} onChange={set("pieces_per_unit")} disabled={packLocked} /></Field>
          <Field label={t("sell_offers.min_qty")} htmlFor="minq" error={errors.min_qty}><Input id="minq" type="number" min={1} value={form.min_qty} onChange={set("min_qty")} /></Field>
          <Field label={t("sell_offers.step_qty")} htmlFor="stepq" error={errors.step_qty}><Input id="stepq" type="number" min={1} value={form.step_qty} onChange={set("step_qty")} /></Field>
        </div>
      </Card>
      <Card>
        <h2 className="mb-2 font-bold text-navy">{t("sell_offers.pricing")}</h2>
        {!canPrice && <p className="mb-2 text-xs text-navy-500">{t("sell_offers.price_forbidden")}</p>}
        <Field label={t("sell_offers.base_price")} htmlFor="price" error={errors.price} hint={preview ? t("sell_offers.per_piece_hint", { amount: formatAmount(Math.round(preview / (Number(form.pieces_per_unit) || 1))) }) : t("sell_offers.price_help")}>
          <Input id="price" inputMode="decimal" value={form.price} onChange={set("price")} disabled={!canPrice} dir="ltr" />
        </Field>
        <fieldset className="mt-3 flex flex-col gap-2">
          <legend className="text-sm font-semibold">{t("sell_offers.tiers")}</legend>
          <p className="text-xs text-navy-500">{t("sell_offers.tiers_help")}</p>
          {form.tiers.map((row, i) => (
            <div key={i} className="flex flex-wrap items-end gap-2">
              <Field label={t("sell_offers.tier_from")} htmlFor={`tq${i}`}><Input id={`tq${i}`} type="number" className="w-28" value={row.min_qty} disabled={!canPrice} onChange={(e) => setForm({ ...form, tiers: form.tiers.map((r, j) => (j === i ? { ...r, min_qty: e.target.value } : r)) })} /></Field>
              <Field label={t("sell_offers.tier_price")} htmlFor={`tp${i}`}><Input id={`tp${i}`} inputMode="decimal" className="w-32" dir="ltr" value={row.price} disabled={!canPrice} onChange={(e) => setForm({ ...form, tiers: form.tiers.map((r, j) => (j === i ? { ...r, price: e.target.value } : r)) })} /></Field>
              {canPrice && <Button variant="ghost" onClick={() => setForm({ ...form, tiers: form.tiers.filter((_, j) => j !== i) })} aria-label={t("sell_offers.remove_tier")}>✕</Button>}
              {errors[`tier_${i}`] && <p className="w-full text-xs text-danger">{errors[`tier_${i}`]}</p>}
            </div>
          ))}
          {canPrice && form.tiers.length < 5 && <div><Button variant="secondary" onClick={() => setForm({ ...form, tiers: [...form.tiers, { min_qty: "", price: "" }] })}>{t("sell_offers.add_tier")}</Button></div>}
        </fieldset>
      </Card>
      <Card>
        <h2 className="mb-2 font-bold text-navy">{t("sell_offers.logistics")}</h2>
        <div className="grid gap-2 sm:grid-cols-3">
          {!offer && <Field label={t("sell_offers.initial_stock")} htmlFor="phys"><Input id="phys" type="number" min={0} value={form.physical_qty} onChange={set("physical_qty")} /></Field>}
          <Field label={t("sell_offers.low_threshold")} htmlFor="low"><Input id="low" type="number" min={0} value={form.low_stock_threshold} onChange={set("low_stock_threshold")} /></Field>
          <Field label={t("sell_offers.lead_time")} htmlFor="lead"><Input id="lead" type="number" min={0} max={60} value={form.lead_time_days} onChange={set("lead_time_days")} /></Field>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_published} onChange={(e) => setForm({ ...form, is_published: e.target.checked })} /> {t("sell_offers.publish")}</label>
        <p className="text-xs text-navy-500">{t("sell_offers.publish_help")}</p>
      </Card>
      {save.error && save.error.code !== "VERSION_CONFLICT" && <ErrorText error={save.error} />}
      <div className="flex flex-wrap gap-2">
        <Button onClick={submit} loading={save.isPending}>{t("common.save")}</Button>
        <Link to="/sell/offers" className="rounded-lg px-4 py-2 font-semibold text-petrol">{t("common.cancel")}</Link>
        {offer && !offer.archived && can("catalog.edit") && <Button variant="danger" className="ms-auto" onClick={() => setArchiveOpen(true)}>{t("sell_offers.archive")}</Button>}
      </div>
      <Dialog open={archiveOpen} title={t("sell_offers.archive")} onClose={() => setArchiveOpen(false)} footer={<><Button variant="secondary" onClick={() => setArchiveOpen(false)}>{t("common.cancel")}</Button><Button variant="danger" loading={archive.isPending} onClick={() => archive.mutate()}>{t("common.confirm")}</Button></>}>
        <p className="text-sm">{t("sell_offers.archive_help")}</p>
        {archive.error && <ErrorText error={archive.error} />}
      </Dialog>
    </div>
  );
}

function ProductPicker({ value, onChange, error }: { value: Product | null; onChange: (p: Product) => void; error?: string }) {
  const { t, i18n } = useTranslation();
  const [q, setQ] = useState("");
  const [submitOpen, setSubmitOpen] = useState(false);
  const list = useQuery({ queryKey: ["seller-products", q], queryFn: () => api.get<Page<Product>>("/api/v1/seller/products", {}, { q, page_size: 10 }), enabled: q.length >= 2, placeholderData: keepPreviousData });
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("sell_offers.product")}</h2>
      {value ? (
        <p className="text-sm"><span className="font-semibold">{productName(value, i18n.language)}</span> {value.variant} {value.brand && `· ${value.brand}`} {value.status !== "APPROVED" && <Badge tone="warn">{t(`product_status.${value.status}`)}</Badge>}</p>
      ) : <p className="text-sm text-navy-500">{t("sell_offers.pick_product")}</p>}
      <div className="mt-2"><Field label={t("sell_offers.search_product")} htmlFor="pp-q" error={error}><Input id="pp-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("sell_offers.search_product_ph")} /></Field></div>
      {list.data && (
        <ul className="mt-2 divide-y divide-navy-100 text-sm">
          {list.data.results.map((p) => <li key={p.id}><button type="button" className="w-full py-2 text-start hover:bg-canvas" onClick={() => onChange(p)}>{productName(p, i18n.language)} {p.variant} {p.brand && `· ${p.brand}`} {p.gtin && <bdi className="text-navy-500">{p.gtin}</bdi>}</button></li>)}
          {list.data.count === 0 && <li className="py-2 text-navy-500">{t("sell_offers.no_product")}</li>}
        </ul>
      )}
      <Button className="mt-2" variant="ghost" onClick={() => setSubmitOpen(true)}>{t("sell_offers.submit_product")}</Button>
      <SubmitProductDialog open={submitOpen} onClose={() => setSubmitOpen(false)} onCreated={(p) => { onChange(p); setSubmitOpen(false); }} />
    </Card>
  );
}

function SubmitProductDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (p: Product) => void }) {
  const { t, i18n } = useTranslation();
  const cats = useCategories();
  const [f, setF] = useState({ category: "", brand: "", name_fr: "", name_ar: "", variant: "", net_content: "", net_unit: "", gtin: "" });
  const m = useMutation({
    mutationFn: () => api.post<Product>("/api/v1/seller/products", { ...f, net_content: f.net_content ? f.net_content.replace(",", ".") : null }),
    onSuccess: onCreated,
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog open={open} title={t("sell_offers.submit_product")} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button loading={m.isPending} onClick={() => m.mutate()}>{t("common.send")}</Button></>}>
      <p className="mb-2 text-xs text-navy-500">{t("sell_offers.submit_help")}</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label={t("catalog.category")} htmlFor="sp-cat"><Select id="sp-cat" value={f.category} onChange={set("category")}><option value="">—</option>{cats.data?.map((c) => <option key={c.code} value={c.code}>{i18n.language === "ar" ? c.name_ar : c.name_fr}</option>)}</Select></Field>
        <Field label={t("sell_offers.brand")} htmlFor="sp-brand"><Input id="sp-brand" value={f.brand} onChange={set("brand")} /></Field>
        <Field label={t("sell_offers.name_fr")} htmlFor="sp-fr"><Input id="sp-fr" value={f.name_fr} onChange={set("name_fr")} /></Field>
        <Field label={t("sell_offers.name_ar")} htmlFor="sp-ar"><Input id="sp-ar" dir="rtl" value={f.name_ar} onChange={set("name_ar")} /></Field>
        <Field label={t("sell_offers.variant")} htmlFor="sp-var"><Input id="sp-var" value={f.variant} onChange={set("variant")} /></Field>
        <Field label="GTIN" htmlFor="sp-gtin"><Input id="sp-gtin" inputMode="numeric" dir="ltr" value={f.gtin} onChange={set("gtin")} /></Field>
        <Field label={t("sell_offers.net_content")} htmlFor="sp-net"><Input id="sp-net" inputMode="decimal" value={f.net_content} onChange={set("net_content")} /></Field>
        <Field label={t("sell_offers.net_unit")} htmlFor="sp-unit"><Select id="sp-unit" value={f.net_unit} onChange={set("net_unit")}><option value="">—</option>{["L", "ML", "KG", "G", "UNIT"].map((u) => <option key={u} value={u}>{u}</option>)}</Select></Field>
      </div>
      {m.error && <div className="mt-2"><ErrorText error={m.error} /></div>}
    </Dialog>
  );
}
