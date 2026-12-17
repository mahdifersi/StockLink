import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { api, ApiError, newKey } from "@/api/client";
import type { Balance, Movement, Page } from "@/api/types";
import { Alert, Badge, Button, Dialog, EmptyState, ErrorText, Field, Input, PageHeader, Pagination, QueryState, Select } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

const MANUAL = ["RECEIPT", "STORE_SALE", "ADJUSTMENT"] as const;

export function StockPage() {
  const { t, i18n } = useTranslation();
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const page = Number(params.get("page") ?? "1");
  const low = params.get("low") === "1";
  const q = params.get("q") ?? "";
  const query = useQuery({ queryKey: ["inventory", page, low, q], queryFn: () => api.get<Page<Balance>>("/api/v1/seller/inventory", {}, { page, q, low_stock: low ? 1 : undefined }), placeholderData: keepPreviousData });
  const [adjust, setAdjust] = useState<Balance | null>(null);
  const [history, setHistory] = useState<Balance | null>(null);
  return (
    <div>
      <PageHeader title={t("stock.title")} subtitle={t("stock.subtitle")} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <form className="flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); setParams({ q: String(new FormData(e.currentTarget).get("q") ?? ""), ...(low ? { low: "1" } : {}) }); }}>
          <label htmlFor="st-q" className="sr-only">{t("sell_offers.search")}</label>
          <Input id="st-q" name="q" defaultValue={q} placeholder={t("sell_offers.search")} />
          <Button type="submit" variant="secondary">{t("common.search")}</Button>
        </form>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={low} onChange={(e) => setParams(e.target.checked ? { q, low: "1" } : { q })} /> {t("stock.only_low")}</label>
      </div>
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("stock.empty")} /> : undefined}>
        <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
          <table className="w-full text-sm">
            <caption className="sr-only">{t("stock.title")}</caption>
            <thead className="bg-canvas text-xs text-navy-500"><tr>
              <th className="p-2 text-start">{t("offer.product")}</th><th className="p-2 text-end">{t("stock.physical")}</th><th className="p-2 text-end">{t("stock.reserved")}</th>
              <th className="p-2 text-end">{t("stock.available")}</th><th className="p-2 text-end">{t("stock.threshold")}</th><th className="p-2">{t("stock.updated")}</th><th className="p-2" />
            </tr></thead>
            <tbody className="divide-y divide-navy-100">
              {query.data?.results.map((b) => (
                <tr key={b.offer_id}>
                  <td className="p-2"><span className="font-medium">{i18n.language === "ar" && b.product_name_ar ? b.product_name_ar : b.product_name_fr}</span> <span className="text-navy-500">{b.variant}</span><br /><bdi className="text-xs text-navy-500">{b.sku}</bdi></td>
                  <td className="p-2 text-end tabular-nums">{b.physical_qty}</td>
                  <td className="p-2 text-end tabular-nums">{b.reserved_qty}</td>
                  <td className="p-2 text-end font-semibold tabular-nums">{b.available_qty}{b.low_stock && <span className="ms-1"><Badge tone="warn">{t("stock.low")}</Badge></span>}</td>
                  <td className="p-2 text-end tabular-nums">{b.low_stock_threshold}</td>
                  <td className="p-2 text-xs">{formatDateTime(b.updated_at, i18n.language)}</td>
                  <td className="p-2"><div className="flex gap-1">{can("stock.adjust") && <Button variant="secondary" onClick={() => setAdjust(b)}>{t("stock.adjust")}</Button>}<Button variant="ghost" onClick={() => setHistory(b)}>{t("stock.history")}</Button></div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={(p) => setParams({ q, page: String(p), ...(low ? { low: "1" } : {}) })} />
      </QueryState>
      {adjust && <AdjustDialog balance={adjust} onClose={() => setAdjust(null)} />}
      {history && <HistoryDialog balance={history} onClose={() => setHistory(null)} />}
    </div>
  );
}

function AdjustDialog({ balance, onClose }: { balance: Balance; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [current, setCurrent] = useState(balance);
  const [reason, setReason] = useState<(typeof MANUAL)[number]>("RECEIPT");
  const [qty, setQty] = useState("");
  const [comment, setComment] = useState("");
  // One key per intended adjustment: a retry after a network error never applies it twice.
  const [key, setKey] = useState(newKey);
  const delta = reason === "RECEIPT" ? Math.abs(Number(qty)) : reason === "STORE_SALE" ? -Math.abs(Number(qty)) : Number(qty);
  const m = useMutation({
    mutationFn: () => api.post<{ balance: Balance }>("/api/v1/seller/inventory/{offer_id}/adjustments", { physical_delta: delta, reason, comment, expected_version: current.version, client_key: key }, { offer_id: current.offer_id }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["inventory"] }); void qc.invalidateQueries({ queryKey: ["seller-offers"] }); onClose(); },
    onError: async (e: ApiError) => {
      if (e.code === "STOCK_VERSION_CONFLICT" || e.code === "VERSION_CONFLICT") {
        const fresh = await api.get<Page<Balance>>("/api/v1/seller/inventory", {}, { q: current.sku });
        const b = fresh.results.find((x) => x.offer_id === current.offer_id);
        if (b) setCurrent(b);
        setKey(newKey());
      }
    },
  });
  const after = current.physical_qty + (Number.isFinite(delta) ? delta : 0);
  const invalid = !qty || !Number.isInteger(Number(qty)) || Number(qty) === 0 || comment.trim().length < 3 || after < current.reserved_qty;
  return (
    <Dialog open title={`${t("stock.adjust")} · ${current.sku}`} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button loading={m.isPending} disabled={invalid} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
      <div className="flex flex-col gap-2">
        {m.error && ["STOCK_VERSION_CONFLICT", "VERSION_CONFLICT"].includes(m.error.code) && <Alert tone="warn" title={t("codes.VERSION_CONFLICT")}>{t("stock.conflict")}</Alert>}
        <p className="text-sm">{t("stock.current", { physical: current.physical_qty, reserved: current.reserved_qty, available: current.available_qty })}</p>
        <Field label={t("stock.reason")} htmlFor="adj-reason"><Select id="adj-reason" value={reason} onChange={(e) => setReason(e.target.value as (typeof MANUAL)[number])}>{MANUAL.map((r) => <option key={r} value={r}>{t(`movement.${r}`)}</option>)}</Select></Field>
        <Field label={reason === "ADJUSTMENT" ? t("stock.delta") : t("stock.quantity")} htmlFor="adj-qty" hint={reason === "ADJUSTMENT" ? t("stock.delta_help") : undefined}><Input id="adj-qty" type="number" value={qty} onChange={(e) => setQty(e.target.value)} /></Field>
        <Field label={t("stock.comment")} htmlFor="adj-comment"><Input id="adj-comment" maxLength={240} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        <p className={after < current.reserved_qty ? "text-sm font-semibold text-danger" : "text-sm"}>{t("stock.after", { n: after })}{after < current.reserved_qty ? ` — ${t("codes.BELOW_RESERVED")}` : ""}</p>
        {m.error && !["STOCK_VERSION_CONFLICT", "VERSION_CONFLICT"].includes(m.error.code) && <ErrorText error={m.error} />}
      </div>
    </Dialog>
  );
}

function HistoryDialog({ balance, onClose }: { balance: Balance; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const [page, setPage] = useState(1);
  const [reason, setReason] = useState("");
  const q = useQuery({ queryKey: ["movements", balance.offer_id, page, reason], queryFn: () => api.get<Page<Movement>>("/api/v1/seller/inventory/{offer_id}/movements", { offer_id: balance.offer_id }, { page, reason }), placeholderData: keepPreviousData });
  return (
    <Dialog open title={`${t("stock.history")} · ${balance.sku}`} onClose={onClose}>
      <Field label={t("stock.reason")} htmlFor="mv-reason"><Select id="mv-reason" value={reason} onChange={(e) => { setReason(e.target.value); setPage(1); }}><option value="">{t("common.all")}</option>{["RECEIPT", "ORDER_RESERVED", "ORDER_RELEASED", "ORDER_SHIPPED", "RETURN_RESTOCK", "STORE_SALE", "ADJUSTMENT", "IMPORT", "INITIAL"].map((r) => <option key={r} value={r}>{t(`movement.${r}`)}</option>)}</Select></Field>
      <QueryState query={q}>
        <ul className="mt-2 divide-y divide-navy-100 text-sm">
          {q.data?.results.map((m) => (
            <li key={m.id} className="py-1">
              <p><span className="font-medium">{t(`movement.${m.reason}`)}</span> · {m.physical_delta !== 0 && <span className="tabular-nums">{t("stock.physical")} {m.physical_delta > 0 ? "+" : ""}{m.physical_delta}</span>} {m.reserved_delta !== 0 && <span className="tabular-nums">{t("stock.reserved")} {m.reserved_delta > 0 ? "+" : ""}{m.reserved_delta}</span>}</p>
              <p className="text-xs text-navy-500">{formatDateTime(m.created_at, i18n.language)} · {m.actor ?? "StockLink"} · {t("stock.after_short", { physical: m.physical_after, reserved: m.reserved_after })}{m.comment ? ` · ${m.comment}` : ""}</p>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={q.data?.num_pages ?? 1} onPage={setPage} />
      </QueryState>
    </Dialog>
  );
}
