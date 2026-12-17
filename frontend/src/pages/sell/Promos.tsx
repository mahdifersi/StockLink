import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { api } from "@/api/client";
import type { Page, PromoCode } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, EmptyState, ErrorText, Field, Input, Money, PageHeader, QueryState, Select } from "@/components/ui";
import { formatDate, parsePercent, parseTND } from "@/lib/format";
import { useSession } from "@/lib/session";

const TUNIS_OFFSET = "+01:00"; // Africa/Tunis, no daylight saving time

function valueLabel(p: PromoCode) {
  return p.kind === "PERCENT" ? `${((p.percent_bp ?? 0) / 100).toLocaleString("fr-FR")} %` : null;
}

export function PromoCodesPage() {
  const { t, i18n } = useTranslation();
  const { can } = useSession();
  const qc = useQueryClient();
  const [status, setStatus] = useState("all");
  const [creating, setCreating] = useState(false);
  const list = useQuery({
    queryKey: ["promo-codes", status],
    queryFn: () => api.get<Page<PromoCode>>("/api/v1/seller/promo-codes", {}, { status, page_size: 100 }),
    enabled: can("prices.edit"),
  });
  const toggle = useMutation({
    mutationFn: (p: PromoCode) => api.patch<PromoCode>("/api/v1/seller/promo-codes/{promo_id}", { is_active: !p.is_active, expected_version: p.version }, { promo_id: p.id }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["promo-codes"] }),
  });
  if (!can("prices.edit")) return <Alert tone="info">{t("promo.owner_only")}</Alert>;
  const items = list.data?.results ?? [];
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader title={t("promo.title")} subtitle={t("promo.subtitle")} actions={<Button onClick={() => setCreating(true)}>{t("promo.new")}</Button>} />
      <div className="flex flex-wrap gap-2" role="group" aria-label={t("promo.filter")}>
        {["all", "active", "inactive"].map((s) => (
          <Button key={s} variant={status === s ? "primary" : "secondary"} aria-pressed={status === s} onClick={() => setStatus(s)}>{t(`promo.status.${s}`)}</Button>
        ))}
      </div>
      <ErrorText error={toggle.error} />
      <QueryState query={list} empty={list.data && items.length === 0 ? <EmptyState title={t("promo.empty")}>{t("promo.empty_help")}</EmptyState> : undefined}>
        <ul className="flex flex-col gap-3">
          {items.map((p) => {
            const now = Date.now();
            const expired = !!p.ends_at && new Date(p.ends_at).getTime() <= now;
            const exhausted = p.max_uses !== null && p.uses >= p.max_uses;
            return (
              <li key={p.id}>
                <Card className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2">
                      <bdi className="font-mono text-lg font-bold text-navy">{p.code}</bdi>
                      <span className="font-semibold">{valueLabel(p) ?? <Money value={p.amount_millimes} />}</span>
                      {!p.is_active ? <Badge tone="neutral">{t("promo.state.inactive")}</Badge> : expired ? <Badge tone="warn">{t("promo.state.expired")}</Badge> : exhausted ? <Badge tone="warn">{t("promo.state.exhausted")}</Badge> : <Badge tone="ok">{t("promo.state.active")}</Badge>}
                    </p>
                    {p.description && <p className="text-sm">{p.description}</p>}
                    <p className="text-xs text-navy-500">
                      {p.min_subtotal_millimes > 0 && <>{t("promo.min")} <Money value={p.min_subtotal_millimes} /> · </>}
                      {p.starts_at && <>{t("promo.from")} {formatDate(p.starts_at, i18n.language)} · </>}
                      {p.ends_at && <>{t("promo.until")} {formatDate(p.ends_at, i18n.language)} · </>}
                      {p.max_uses !== null ? t("promo.uses_of", { n: p.uses, max: p.max_uses }) : t("promo.uses", { n: p.uses })}
                      {p.max_uses_per_buyer !== null && <> · {t("promo.per_buyer", { n: p.max_uses_per_buyer })}</>}
                    </p>
                    <p className="text-xs text-navy-500">{t("promo.discount_total")} <Money value={p.discount_total_millimes} /></p>
                  </div>
                  <Button variant={p.is_active ? "secondary" : "primary"} loading={toggle.isPending && toggle.variables?.id === p.id} onClick={() => toggle.mutate(p)}>
                    {p.is_active ? t("promo.deactivate") : t("promo.activate")}
                  </Button>
                </Card>
              </li>
            );
          })}
        </ul>
      </QueryState>
      <CreatePromoDialog open={creating} onClose={() => setCreating(false)} onCreated={() => { setCreating(false); void qc.invalidateQueries({ queryKey: ["promo-codes"] }); }} />
    </div>
  );
}

function CreatePromoDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const { t } = useTranslation();
  const empty = { code: "", description: "", kind: "PERCENT" as "PERCENT" | "AMOUNT", value: "", min: "", starts: "", ends: "", maxUses: "", perBuyer: "1" };
  const [form, setForm] = useState(empty);
  const set = (patch: Partial<typeof empty>) => setForm((f) => ({ ...f, ...patch }));
  const percent = form.kind === "PERCENT" ? parsePercent(form.value) : null;
  const amount = form.kind === "AMOUNT" ? parseTND(form.value) : null;
  const min = form.min ? parseTND(form.min) : 0;
  const valueOk = form.kind === "PERCENT" ? percent !== null : amount !== null && amount > 0;
  const datesOk = !form.starts || !form.ends || form.ends >= form.starts;
  const codeOk = /^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$/.test(form.code.trim());
  const canSave = codeOk && valueOk && min !== null && datesOk;
  const create = useMutation({
    mutationFn: () => api.post<PromoCode>("/api/v1/seller/promo-codes", {
      code: form.code.trim().toUpperCase(),
      description: form.description.trim(),
      kind: form.kind,
      percent_bp: form.kind === "PERCENT" ? percent : null,
      amount_millimes: form.kind === "AMOUNT" ? amount : null,
      min_subtotal_millimes: min ?? 0,
      starts_at: form.starts ? `${form.starts}T00:00:00${TUNIS_OFFSET}` : null,
      ends_at: form.ends ? `${form.ends}T23:59:59${TUNIS_OFFSET}` : null,
      max_uses: form.maxUses ? Number(form.maxUses) : null,
      max_uses_per_buyer: form.perBuyer ? Number(form.perBuyer) : null,
    }),
    onSuccess: () => { setForm(empty); onCreated(); },
  });
  return (
    <Dialog open={open} title={t("promo.new")} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button disabled={!canSave} loading={create.isPending} onClick={() => create.mutate()}>{t("common.save")}</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("promo.code")} htmlFor="promo-code" hint={t("promo.code_hint")} error={form.code && !codeOk ? t("codes.PROMO_CODE_FORMAT") : null}>
          <Input id="promo-code" dir="ltr" maxLength={32} autoCapitalize="characters" value={form.code} onChange={(e) => set({ code: e.target.value })} />
        </Field>
        <Field label={t("promo.kind")} htmlFor="promo-kind">
          <Select id="promo-kind" value={form.kind} onChange={(e) => set({ kind: e.target.value as "PERCENT" | "AMOUNT", value: "" })}>
            <option value="PERCENT">{t("promo.kinds.PERCENT")}</option>
            <option value="AMOUNT">{t("promo.kinds.AMOUNT")}</option>
          </Select>
        </Field>
        <Field label={form.kind === "PERCENT" ? t("promo.percent") : t("promo.amount")} htmlFor="promo-value" hint={form.kind === "PERCENT" ? t("promo.percent_hint") : t("sell_offers.price_help")} error={form.value && !valueOk ? t("promo.value_invalid") : null}>
          <Input id="promo-value" dir="ltr" inputMode="decimal" value={form.value} onChange={(e) => set({ value: e.target.value })} />
        </Field>
        <Field label={t("promo.min_subtotal")} htmlFor="promo-min" hint={t("promo.min_hint")}>
          <Input id="promo-min" dir="ltr" inputMode="decimal" value={form.min} onChange={(e) => set({ min: e.target.value })} />
        </Field>
        <Field label={t("promo.starts")} htmlFor="promo-starts"><Input id="promo-starts" type="date" value={form.starts} onChange={(e) => set({ starts: e.target.value })} /></Field>
        <Field label={t("promo.ends")} htmlFor="promo-ends" error={!datesOk ? t("codes.PROMO_PERIOD") : null}><Input id="promo-ends" type="date" value={form.ends} onChange={(e) => set({ ends: e.target.value })} /></Field>
        <Field label={t("promo.max_uses")} htmlFor="promo-max" hint={t("promo.unlimited_hint")}><Input id="promo-max" type="number" min={1} value={form.maxUses} onChange={(e) => set({ maxUses: e.target.value })} /></Field>
        <Field label={t("promo.max_per_buyer")} htmlFor="promo-per-buyer" hint={t("promo.unlimited_hint")}><Input id="promo-per-buyer" type="number" min={1} value={form.perBuyer} onChange={(e) => set({ perBuyer: e.target.value })} /></Field>
        <div className="sm:col-span-2">
          <Field label={t("promo.description")} htmlFor="promo-desc" hint={t("promo.description_hint")}><Input id="promo-desc" maxLength={200} value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
        </div>
      </div>
      <p className="mt-2 text-xs text-navy-500">{t("promo.rules")}</p>
      <ErrorText error={create.error} />
    </Dialog>
  );
}
