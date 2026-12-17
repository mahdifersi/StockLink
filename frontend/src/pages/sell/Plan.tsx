import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { api, ApiError } from "@/api/client";
import type { Member, Offer, Page, Plan, PlanRequest, SubscriptionPeriod } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, ErrorText, Money, PageHeader, QueryState, Stat } from "@/components/ui";
import { formatDate, formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";

interface SubscriptionView {
  active: boolean; current: SubscriptionPeriod | null; last: SubscriptionPeriod | null;
  usage: { published_offers: number; active_members: number; max_published_offers: number; max_active_members: number };
  history: SubscriptionPeriod[]; pending_request: PlanRequest | null; requests: PlanRequest[]; plans: Plan[]; trial_used: boolean;
}

export function PlanPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const { refresh } = useSession();
  const q = useQuery({ queryKey: ["subscription"], queryFn: () => api.get<SubscriptionView>("/api/v1/seller/subscription") });
  const [chosen, setChosen] = useState<Plan | null>(null);
  const cancel = useMutation({ mutationFn: (id: string) => api.post("/api/v1/seller/plan-requests/{request_id}/cancel", {}, { request_id: id }), onSuccess: () => void qc.invalidateQueries({ queryKey: ["subscription"] }) });
  const d = q.data;
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <PageHeader title={t("plan.title")} subtitle={t("plan.subtitle")} />
      <QueryState query={q}>
        {d && (
          <>
            {!d.active && <Alert tone="danger" title={t("plan.expired_title")}>{t("plan.expired_help")}</Alert>}
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label={t("plan.current")} value={d.current ? d.current.plan.name : "—"} />
              <Stat label={t("plan.ends")} value={d.current ? formatDate(d.current.ends_at, i18n.language) : d.last ? formatDate(d.last.ends_at, i18n.language) : "—"} />
              <Stat label={t("plan.offers_usage")} value={`${d.usage.published_offers} / ${d.usage.max_published_offers}`} />
              <Stat label={t("plan.members_usage")} value={`${d.usage.active_members} / ${d.usage.max_active_members}`} />
            </div>
            {d.pending_request && (
              <Alert tone="info" title={t("plan.pending", { plan: d.pending_request.plan.name })} action={<Button variant="secondary" loading={cancel.isPending} onClick={() => cancel.mutate(d.pending_request!.id)}>{t("plan.cancel_request")}</Button>}>
                {t("plan.pending_help", { date: formatDateTime(d.pending_request.created_at, i18n.language) })}
              </Alert>
            )}
            <Card>
              <h2 className="mb-1 font-bold text-navy">{t("plan.choose")}</h2>
              <p className="mb-3 text-sm text-navy-500">{t("plan.offline_payment")}</p>
              <div className="grid gap-3 sm:grid-cols-2">
                {d.plans.map((p) => (
                  <div key={p.id} className="flex flex-col gap-1 rounded-xl border border-navy-100 p-3">
                    <p className="font-bold text-navy">{p.name} {d.current?.plan.code === p.code && <Badge tone="ok">{t("plan.current")}</Badge>}</p>
                    <p><Money value={p.monthly_price_millimes} strong /> / {t("plan.month")}</p>
                    <p className="text-sm">{t("plan.limits", { offers: p.max_published_offers, members: p.max_active_members })}</p>
                    <Button className="mt-auto" variant="secondary" disabled={!!d.pending_request} onClick={() => setChosen(p)}>{d.current?.plan.code === p.code ? t("plan.renew") : t("plan.request")}</Button>
                  </div>
                ))}
              </div>
            </Card>
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("plan.history")}</h2>
              <ul className="divide-y divide-navy-100 text-sm">
                {d.history.map((s) => <li key={s.id} className="flex flex-wrap justify-between gap-2 py-1"><span>{s.plan.name} · {formatDate(s.starts_at, i18n.language)} → {formatDate(s.ends_at, i18n.language)}</span><span>{s.receipt ? <>{t("plan.receipt")} <bdi>{s.receipt.number}</bdi> · <Money value={s.receipt.amount_millimes} /></> : <Badge>{t(`sub_status.${s.status}`, { defaultValue: s.status })}</Badge>}</span></li>)}
              </ul>
              {d.requests.length > 0 && (
                <>
                  <h3 className="mb-1 mt-3 text-sm font-semibold">{t("plan.requests")}</h3>
                  <ul className="text-sm">{d.requests.map((r) => <li key={r.id}>{r.plan.name} · {formatDate(r.created_at, i18n.language)} · <Badge>{t(`request_status.${r.status}`, { defaultValue: r.status })}</Badge>{r.decision_reason ? ` · ${r.decision_reason}` : ""}</li>)}</ul>
                </>
              )}
            </Card>
          </>
        )}
      </QueryState>
      {chosen && d && <RequestDialog plan={chosen} usage={d.usage} onClose={() => setChosen(null)} onDone={() => { setChosen(null); void qc.invalidateQueries({ queryKey: ["subscription"] }); void refresh(); }} />}
    </div>
  );
}

/** Downgrade: the owner picks which offers and members stay within the new plan's limits. */
function RequestDialog({ plan, usage, onClose, onDone }: { plan: Plan; usage: SubscriptionView["usage"]; onClose: () => void; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const needOffers = usage.published_offers > plan.max_published_offers;
  const needMembers = usage.active_members > plan.max_active_members;
  const offers = useQuery({ queryKey: ["seller-offers", "published-all"], queryFn: () => api.get<Page<Offer>>("/api/v1/seller/offers", {}, { status: "published", page_size: 100 }), enabled: needOffers });
  const members = useQuery({ queryKey: ["members"], queryFn: () => api.get<{ members: Member[] }>("/api/v1/organization/members"), enabled: needMembers });
  const [keepOffers, setKeepOffers] = useState<string[]>([]);
  const [keepMembers, setKeepMembers] = useState<number[]>([]);
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/seller/plan-requests", { plan_code: plan.code, ...(needOffers ? { keep_offer_ids: keepOffers } : {}), ...(needMembers ? { keep_membership_ids: keepMembers } : {}) }),
    onSuccess: onDone,
  });
  const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const err = m.error as ApiError | null;
  return (
    <Dialog open title={t("plan.request_for", { plan: plan.name })} onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button loading={m.isPending} disabled={(needOffers && (keepOffers.length === 0 || keepOffers.length > plan.max_published_offers))} onClick={() => m.mutate()}>{t("common.send")}</Button></>}>
      <p className="mb-2 text-sm">{t("plan.request_help")}</p>
      {needOffers && (
        <fieldset className="mb-3">
          <legend className="text-sm font-semibold">{t("plan.keep_offers", { n: plan.max_published_offers, selected: keepOffers.length })}</legend>
          <div className="max-h-60 overflow-y-auto">
            {offers.data?.results.map((o) => <label key={o.id} className="flex items-center gap-2 py-0.5 text-sm"><input type="checkbox" checked={keepOffers.includes(o.id)} onChange={() => setKeepOffers(toggle(keepOffers, o.id))} /> <bdi>{o.sku}</bdi> · {i18n.language === "ar" && o.product.name_ar ? o.product.name_ar : o.product.name_fr}</label>)}
          </div>
        </fieldset>
      )}
      {needMembers && (
        <fieldset className="mb-3">
          <legend className="text-sm font-semibold">{t("plan.keep_members", { n: plan.max_active_members })}</legend>
          {members.data?.members.filter((x) => x.status === "ACTIVE").map((x) => <label key={x.id} className="flex items-center gap-2 py-0.5 text-sm"><input type="checkbox" disabled={x.role === "OWNER"} checked={x.role === "OWNER" || keepMembers.includes(x.id)} onChange={() => setKeepMembers(toggle(keepMembers, x.id))} /> {x.full_name || x.email} · {t(`roles.${x.role}`)}</label>)}
        </fieldset>
      )}
      {err && <ErrorText error={err} />}
    </Dialog>
  );
}
