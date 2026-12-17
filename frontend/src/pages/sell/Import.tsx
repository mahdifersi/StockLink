import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api, ApiError, fileUrl, newKey } from "@/api/client";
import type { ImportBatch, Page } from "@/api/types";
import { Alert, Badge, Button, Card, ErrorText, Money, PageHeader, Stat } from "@/components/ui";
import { formatDateTime } from "@/lib/format";

const MAX_BYTES = 5 * 1024 * 1024;

export function ImportPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [batch, setBatch] = useState<ImportBatch | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const history = useQuery({ queryKey: ["imports"], queryFn: () => api.get<Page<ImportBatch>>("/api/v1/seller/imports", {}, { page_size: 10 }) });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      form.append("import_id", newKey()); // replays of the same upload return the same preview
      return api.upload<ImportBatch>("/api/v1/seller/imports", form);
    },
    onSuccess: (b) => { setBatch(b); void qc.invalidateQueries({ queryKey: ["imports"] }); },
  });
  const confirm = useMutation({
    mutationFn: () => api.post<ImportBatch>("/api/v1/seller/imports/{batch_id}/confirm", {}, { batch_id: batch?.id }),
    onSuccess: (b) => { setBatch(b); void qc.invalidateQueries({ queryKey: ["imports"] }); void qc.invalidateQueries({ queryKey: ["seller-offers"] }); },
    onError: (e: ApiError) => { if (e.code === "IMPORT_CONFLICT" && batch) setBatch({ ...batch, status: "CONFLICT", can_confirm: false }); },
  });
  const onFile = (f: File | undefined) => {
    setLocalError(null); setBatch(null); upload.reset(); confirm.reset();
    if (!f) return;
    if (f.size > MAX_BYTES) { setLocalError(t("imports.too_big")); return; }
    if (!/\.(csv|xlsx)$/i.test(f.name)) { setLocalError(t("imports.bad_type")); return; }
    upload.mutate(f);
  };
  const s = batch?.summary;
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader title={t("imports.title")} subtitle={t("imports.subtitle")} actions={<Link to="/sell/offers" className="text-sm font-semibold text-petrol underline">{t("sell_offers.title")}</Link>} />
      <Card>
        <ol className="mb-3 list-decimal ps-5 text-sm">
          <li>{t("imports.step1")} <a className="text-petrol underline" href={fileUrl("/api/v1/seller/imports/template.{fmt}", { fmt: "csv" })}>CSV</a> · <a className="text-petrol underline" href={fileUrl("/api/v1/seller/imports/template.{fmt}", { fmt: "xlsx" })}>XLSX</a></li>
          <li>{t("imports.step2")}</li>
          <li>{t("imports.step3")}</li>
        </ol>
        <label htmlFor="import-file" className="text-sm font-semibold">{t("imports.choose")}</label>
        <input id="import-file" type="file" accept=".csv,.xlsx" className="mt-1 block w-full text-sm" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
        <p className="mt-1 text-xs text-navy-500">{t("imports.limits")}</p>
        {upload.isPending && <p className="mt-2 text-sm" role="status">{t("imports.analysing")}</p>}
        {localError && <div className="mt-2"><Alert tone="danger">{localError}</Alert></div>}
        {upload.error && <div className="mt-2"><ErrorText error={upload.error} /></div>}
      </Card>
      {batch && s && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <Stat label={t("imports.rows")} value={s.rows} />
            <Stat label={t("imports.creates")} value={s.creates} />
            <Stat label={t("imports.updates")} value={s.updates} />
            <Stat label={t("imports.unchanged")} value={s.unchanged} />
            <Stat label={t("imports.errors")} value={<span className={s.error_count ? "text-danger" : ""}>{s.error_count}</span>} />
          </div>
          {batch.status === "APPLIED" && <Alert tone="ok" title={t("imports.applied")}>{t("imports.applied_help", { created: batch.result?.created ?? 0, updated: batch.result?.updated ?? 0 })}</Alert>}
          {batch.status === "CONFLICT" && <Alert tone="warn" title={t("codes.IMPORT_CONFLICT")}>{t("imports.conflict_help")}</Alert>}
          {s.error_count > 0 && (
            <Card>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-bold text-danger">{t("imports.error_list", { n: s.error_count, lines: s.error_lines })}</h2>
                <a className="text-sm font-semibold text-petrol underline" href={fileUrl("/api/v1/seller/imports/{batch_id}/errors.csv", { batch_id: batch.id })}>{t("imports.download_errors")}</a>
              </div>
              <p className="mb-2 text-xs text-navy-500">{t("imports.nothing_applied")}</p>
              <div className="max-h-96 overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-navy-500"><tr><th className="text-start">{t("imports.line")}</th><th className="text-start">SKU</th><th className="text-start">{t("imports.column")}</th><th className="text-start">{t("imports.problem")}</th></tr></thead>
                  <tbody className="divide-y divide-navy-100">
                    {batch.errors.map((e, i) => <tr key={i}><td className="py-1">{e.line}</td><td><bdi>{e.sku}</bdi></td><td>{e.column}</td><td>{t(`import_codes.${e.code}`, { defaultValue: e.message })}{e.value ? <span className="text-navy-500"> « {e.value} »</span> : null}</td></tr>)}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
          {s.error_count === 0 && batch.rows.length > 0 && (
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("imports.preview")}</h2>
              <div className="max-h-96 overflow-auto">
                <table className="w-full text-sm">
                  <thead className="text-xs text-navy-500"><tr><th className="text-start">{t("imports.line")}</th><th className="text-start">SKU</th><th className="text-start">{t("offer.product")}</th><th>{t("imports.action")}</th><th className="text-end">{t("sell_offers.base_price")}</th><th className="text-end">{t("stock.physical")}</th></tr></thead>
                  <tbody className="divide-y divide-navy-100">
                    {batch.rows.map((r) => (
                      <tr key={r.line}>
                        <td className="py-1">{r.line}</td><td><bdi>{r.sku}</bdi></td><td>{r.name_fr}</td>
                        <td className="text-center"><Badge tone={r.action === "create" ? "ok" : r.action === "update" ? "info" : "neutral"}>{t(`imports.actions.${r.action}`)}</Badge>{r.changes && Object.keys(r.changes).length > 0 && <span className="block text-xs text-navy-500">{Object.keys(r.changes).join(", ")}</span>}</td>
                        <td className="text-end"><Money value={r.base_price_millimes} /></td><td className="text-end">{r.physical_qty}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {confirm.error && confirm.error.code !== "IMPORT_CONFLICT" && <div className="mt-2"><ErrorText error={confirm.error} /></div>}
              {batch.can_confirm && <Button className="mt-3" loading={confirm.isPending} onClick={() => confirm.mutate()}>{t("imports.confirm", { n: s.creates + s.updates })}</Button>}
            </Card>
          )}
        </>
      )}
      <Card>
        <h2 className="mb-2 font-bold text-navy">{t("imports.history")}</h2>
        <ul className="divide-y divide-navy-100 text-sm">
          {history.data?.results.map((b) => <li key={b.id} className="flex flex-wrap justify-between gap-2 py-1"><span>{b.file_name}</span><span>{formatDateTime(b.created_at, i18n.language)} · <Badge tone={b.status === "APPLIED" ? "ok" : b.status === "PREVIEW" ? "info" : "warn"}>{t(`imports.status.${b.status}`)}</Badge></span></li>)}
          {history.data?.count === 0 && <li className="py-1 text-navy-500">—</li>}
        </ul>
      </Card>
    </div>
  );
}
