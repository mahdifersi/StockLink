import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, fileUrl, type ApiPath } from "@/api/client";
import type { AuditEntry, Category, Metrics, Organization, OrderSummary, Page, Plan, PlanRequest, Product, SubscriptionPeriod } from "@/api/types";
import { MetricsPanel, PeriodPicker, type Period } from "@/components/MetricsPanel";
import { Alert, Badge, Button, Card, Dialog, EmptyState, ErrorText, Field, Input, Money, PageHeader, Pagination, QueryState, Select, Stat, Tabs, Textarea } from "@/components/ui";
import { formatDate, formatDateTime, todayLocal } from "@/lib/format";
import { ORG_TONE, PRODUCT_TONE } from "@/lib/labels";
import { govName, useGovernorates } from "@/lib/reference";
import { OrderStatusBadge } from "@/pages/orders/Orders";

interface AdminDashboard { pending_reviews: number; pending_products: number; open_incidents: number; pending_plan_requests: number; organizations: Record<string, number>; metrics: Metrics; saas_revenue_millimes: number; definitions: Record<string, string> }
interface AdminOrg extends Omit<Organization, "documents"> {
  owner_email: string | null;
  members?: { id: number; email: string; role: string; status: string }[];
  history?: AuditEntry[];
  documents?: { id: string; original_name: string; size: number; created_at: string; content_type?: string }[];
}

function usePaged<T>(key: unknown[], path: ApiPath, query: Record<string, string | number | undefined>) {
  return useQuery({ queryKey: key, queryFn: () => api.get<Page<T>>(path, {}, query), placeholderData: keepPreviousData });
}

export function PlatformHomePage() {
  const { t } = useTranslation();
  const [period, setPeriod] = useState<Period>({ from: "", to: "" });
  const q = useQuery({ queryKey: ["admin-dashboard", period], queryFn: () => api.get<AdminDashboard>("/api/v1/admin/dashboard", {}, { ...period }) });
  const d = q.data;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("platform.title")} />
      <QueryState query={q}>
        {d && (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label={t("platform.pending_reviews")} value={<Link className="underline" to="/platform/reviews">{d.pending_reviews}</Link>} />
              <Stat label={t("platform.pending_products")} value={<Link className="underline" to="/platform/products">{d.pending_products}</Link>} />
              <Stat label={t("platform.open_incidents")} value={<Link className="underline" to="/platform/incidents">{d.open_incidents}</Link>} />
              <Stat label={t("platform.pending_plans")} value={<Link className="underline" to="/platform/plans">{d.pending_plan_requests}</Link>} />
            </div>
            <Card>
              <div className="mb-3 flex flex-wrap items-end justify-between gap-2"><h2 className="font-bold text-navy">{t("reports.title")}</h2><PeriodPicker value={period} onChange={setPeriod} /></div>
              <MetricsPanel metrics={d.metrics} definitions={d.definitions} side="sell" />
              <div className="mt-3 max-w-xs"><Stat label={t("platform.saas_revenue")} value={<Money value={d.saas_revenue_millimes} strong />} help={d.definitions.saas_revenue_millimes} /></div>
            </Card>
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("platform.organizations")}</h2>
              <div className="flex flex-wrap gap-2">{Object.entries(d.organizations).map(([s, n]) => <Link key={s} to={`/platform/reviews?status=${s}`}><Badge tone={ORG_TONE[s]}>{t(`org_status.${s}`)} · {n}</Badge></Link>)}</div>
            </Card>
          </>
        )}
      </QueryState>
    </div>
  );
}

export function ReviewsPage() {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "PENDING_REVIEW";
  const page = Number(params.get("page") ?? "1");
  const q = params.get("q") ?? "";
  const query = usePaged<AdminOrg>(["admin-orgs", status, page, q], "/api/v1/admin/organizations", { status: status === "all" ? undefined : status, page, q });
  return (
    <div>
      <PageHeader title={t("platform.reviews")} />
      <Tabs label={t("platform.reviews")} value={status} onChange={(v) => setParams({ status: v })} options={["PENDING_REVIEW", "APPROVED", "REJECTED", "SUSPENDED", "DRAFT", "all"].map((v) => ({ value: v, label: v === "all" ? t("orders.groups.all") : t(`org_status.${v}`) }))} />
      <form className="mb-3 flex gap-2" role="search" onSubmit={(e) => { e.preventDefault(); setParams({ status, q: String(new FormData(e.currentTarget).get("q") ?? "") }); }}>
        <label htmlFor="rv-q" className="sr-only">{t("common.search")}</label>
        <Input id="rv-q" name="q" defaultValue={q} placeholder={t("platform.search_org")} />
        <Button type="submit" variant="secondary">{t("common.search")}</Button>
      </form>
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("platform.nothing")} /> : undefined}>
        <ul className="flex flex-col gap-2">
          {query.data?.results.map((o) => (
            <li key={o.id}>
              <Link to={`/platform/reviews/${o.id}`} className="flex flex-col gap-1 rounded-xl border border-navy-100 bg-white p-3 hover:border-petrol sm:flex-row sm:items-center sm:justify-between">
                <span><span className="font-semibold">{o.legal_name || o.display_name || "—"}</span> · {t(`kinds.${o.kind}`)} · {o.owner_email}</span>
                <span className="flex items-center gap-2 text-xs"><Badge tone={ORG_TONE[o.status]}>{t(`org_status.${o.status}`)}</Badge>{o.submitted_at && formatDateTime(o.submitted_at, i18n.language)}</span>
              </Link>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={(p) => setParams({ status, q, page: String(p) })} />
      </QueryState>
    </div>
  );
}

const DECISIONS: Record<string, string[]> = { PENDING_REVIEW: ["APPROVE", "REJECT"], APPROVED: ["SUSPEND"], SUSPENDED: ["REINSTATE"], REJECTED: [], DRAFT: [] };

export function ReviewDetailPage() {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const gov = useGovernorates();
  const q = useQuery({ queryKey: ["admin-org", id], queryFn: () => api.get<AdminOrg>("/api/v1/admin/organizations/{org_id}", { org_id: id }) });
  const [decision, setDecision] = useState<string | null>(null);
  const [publicReason, setPublicReason] = useState("");
  const [internal, setInternal] = useState("");
  const m = useMutation({
    mutationFn: () => api.post<AdminOrg>("/api/v1/admin/organizations/{org_id}/review", { decision, public_reason: publicReason, internal_note: internal }, { org_id: id }),
    onSuccess: (o) => { qc.setQueryData(["admin-org", id], o); setDecision(null); setPublicReason(""); setInternal(""); void qc.invalidateQueries({ queryKey: ["admin-orgs"] }); },
  });
  const o = q.data;
  const needsReason = decision === "REJECT" || decision === "SUSPEND";
  return (
    <QueryState query={q}>
      {o && (
        <div className="mx-auto flex max-w-4xl flex-col gap-4">
          <PageHeader title={o.legal_name || o.display_name} subtitle={<span className="flex items-center gap-2"><Badge tone={ORG_TONE[o.status]}>{t(`org_status.${o.status}`)}</Badge>{t(`kinds.${o.kind}`)}</span>} />
          {o.missing_fields && o.missing_fields.length > 0 && <Alert tone="warn" title={t("platform.missing")}>{o.missing_fields.map((f) => t(`fields.${f}`, { defaultValue: f })).join(", ")}</Alert>}
          <Card>
            <dl className="grid gap-1 text-sm sm:grid-cols-2">
              <dt className="text-navy-500">{t("register.display_name")}</dt><dd>{o.display_name}</dd>
              <dt className="text-navy-500">{t("register.business_id")}</dt><dd><bdi>{o.business_id}</bdi></dd>
              <dt className="text-navy-500">{t("register.phone")}</dt><dd><bdi dir="ltr">{o.phone}</bdi></dd>
              <dt className="text-navy-500">{t("register.address")}</dt><dd>{o.address_line}, {o.city}, {govName(gov.data, o.governorate, i18n.language)}</dd>
              <dt className="text-navy-500">{t("platform.owner")}</dt><dd>{o.owner_email}</dd>
            </dl>
          </Card>
          <Card>
            <h2 className="mb-2 font-bold text-navy">{t("platform.documents")}</h2>
            {o.documents?.length ? (
              <ul className="text-sm">{o.documents.map((d) => <li key={d.id}><a className="text-petrol underline" href={fileUrl("/api/v1/organization/documents/{doc_id}/download", { doc_id: d.id })}>{d.original_name}</a> · {Math.ceil(d.size / 1024)} Ko · {formatDate(d.created_at, i18n.language)}</li>)}</ul>
            ) : <p className="text-sm text-navy-500">{t("platform.no_documents")}</p>}
            <p className="mt-1 text-xs text-navy-500">{t("platform.documents_audited")}</p>
          </Card>
          {(DECISIONS[o.status] ?? []).length > 0 && (
            <Card>
              <h2 className="mb-2 font-bold text-navy">{t("platform.decision")}</h2>
              <div className="flex flex-wrap gap-2">{(DECISIONS[o.status] ?? []).map((d) => <Button key={d} variant={d === "APPROVE" || d === "REINSTATE" ? "primary" : "danger"} onClick={() => { m.reset(); setDecision(d); }}>{t(`review.${d}`)}</Button>)}</div>
            </Card>
          )}
          <Card>
            <h2 className="mb-2 font-bold text-navy">{t("platform.history")}</h2>
            <ul className="text-sm">
              {o.history?.map((h) => (
                <li key={h.id} className="border-b border-navy-100 py-1">
                  <span className="font-medium">{h.action}</span> · {h.actor} · {formatDateTime(h.created_at, i18n.language)}
                  {h.public_reason && <p>{t("platform.public_reason")}: {h.public_reason}</p>}
                  {h.internal_note && <p className="text-navy-500">{t("platform.internal_note")}: {h.internal_note}</p>}
                </li>
              ))}
            </ul>
          </Card>
          <Dialog open={!!decision} title={decision ? t(`review.${decision}`) : ""} onClose={() => setDecision(null)} footer={<><Button variant="secondary" onClick={() => setDecision(null)}>{t("common.cancel")}</Button><Button loading={m.isPending} disabled={needsReason && publicReason.trim().length < 3} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
            <div className="flex flex-col gap-2">
              <Field label={t("platform.public_reason")} htmlFor="rv-pub" hint={t("platform.public_reason_help")}><Textarea id="rv-pub" rows={3} value={publicReason} onChange={(e) => setPublicReason(e.target.value)} /></Field>
              <Field label={t("platform.internal_note")} htmlFor="rv-int" hint={t("platform.internal_note_help")}><Textarea id="rv-int" rows={2} value={internal} onChange={(e) => setInternal(e.target.value)} /></Field>
              {m.error && <ErrorText error={m.error} />}
            </div>
          </Dialog>
        </div>
      )}
    </QueryState>
  );
}

interface AdminProduct extends Product { submitted_by: string | null; created_at: string; review_note: string; possible_duplicates: { id: string; name_fr: string; variant: string; gtin: string }[] }

export function ProductsReviewPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [status, setStatus] = useState("PENDING");
  const [page, setPage] = useState(1);
  const query = usePaged<AdminProduct>(["admin-products", status, page], "/api/v1/admin/products", { status, page });
  const [target, setTarget] = useState<{ p: AdminProduct; decision: string } | null>(null);
  const [note, setNote] = useState("");
  const [mergeInto, setMergeInto] = useState("");
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/admin/products/{product_id}/review", { decision: target?.decision, note, merge_into: mergeInto || undefined }, { product_id: target?.p.id }),
    onSuccess: () => { setTarget(null); setNote(""); setMergeInto(""); void qc.invalidateQueries({ queryKey: ["admin-products"] }); },
  });
  return (
    <div>
      <PageHeader title={t("platform.products")} />
      <Tabs label={t("platform.products")} value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={["PENDING", "APPROVED", "REJECTED", "MERGED"].map((v) => ({ value: v, label: t(`product_status.${v}`) }))} />
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("platform.nothing")} /> : undefined}>
        <ul className="flex flex-col gap-2">
          {query.data?.results.map((p) => (
            <li key={p.id}>
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold">{p.name_fr} {p.variant} {p.name_ar && <span dir="rtl" className="text-navy-500">· {p.name_ar}</span>}</p>
                    <p className="text-xs text-navy-500">{i18n.language === "ar" ? p.category.name_ar : p.category.name_fr} · {p.brand ?? "—"} · GTIN <bdi>{p.gtin || "—"}</bdi> · {p.submitted_by ?? "StockLink"} · {formatDate(p.created_at, i18n.language)}</p>
                    {p.review_note && <p className="text-xs">{p.review_note}</p>}
                  </div>
                  <Badge tone={PRODUCT_TONE[p.status]}>{t(`product_status.${p.status}`)}</Badge>
                </div>
                {p.possible_duplicates.length > 0 && <div className="mt-2"><Alert tone="warn" title={t("platform.duplicates")}>{p.possible_duplicates.map((d) => `${d.name_fr} ${d.variant} ${d.gtin}`).join(" · ")}</Alert></div>}
                {p.status === "PENDING" && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button onClick={() => { m.reset(); setTarget({ p, decision: "APPROVE" }); }}>{t("review.APPROVE")}</Button>
                    <Button variant="danger" onClick={() => { m.reset(); setTarget({ p, decision: "REJECT" }); }}>{t("review.REJECT")}</Button>
                    <Button variant="secondary" onClick={() => { m.reset(); setMergeInto(p.possible_duplicates[0]?.id ?? ""); setTarget({ p, decision: "MERGE" }); }}>{t("review.MERGE")}</Button>
                  </div>
                )}
              </Card>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={setPage} />
      </QueryState>
      <Dialog open={!!target} title={target ? t(`review.${target.decision}`) : ""} onClose={() => setTarget(null)} footer={<><Button variant="secondary" onClick={() => setTarget(null)}>{t("common.cancel")}</Button><Button loading={m.isPending} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
        <div className="flex flex-col gap-2">
          {target?.decision === "MERGE" && (
            <Field label={t("platform.merge_into")} htmlFor="mg" hint={t("platform.merge_help")}>
              {target.p.possible_duplicates.length > 0 ? (
                <Select id="mg" value={mergeInto} onChange={(e) => setMergeInto(e.target.value)}>{target.p.possible_duplicates.map((d) => <option key={d.id} value={d.id}>{d.name_fr} {d.variant} {d.gtin}</option>)}</Select>
              ) : <Input id="mg" value={mergeInto} onChange={(e) => setMergeInto(e.target.value)} dir="ltr" />}
            </Field>
          )}
          <Field label={t("platform.public_reason")} htmlFor="pnote"><Textarea id="pnote" rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          {m.error && <ErrorText error={m.error} />}
        </div>
      </Dialog>
    </div>
  );
}

export function CategoriesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-categories"], queryFn: () => api.get<Category[]>("/api/v1/admin/categories") });
  const empty = { code: "", name_fr: "", name_ar: "", parent: "", position: "0" };
  const [f, setF] = useState(empty);
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["admin-categories"] }); void qc.invalidateQueries({ queryKey: ["categories"] }); };
  const create = useMutation({ mutationFn: () => api.post("/api/v1/admin/categories", { ...f, position: Number(f.position) || 0, parent: f.parent || undefined }), onSuccess: () => { setF(empty); refresh(); } });
  const toggle = useMutation({ mutationFn: (c: Category) => api.patch("/api/v1/admin/categories/{category_id}", { is_active: !c.is_active }, { category_id: c.id }), onSuccess: refresh });
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <PageHeader title={t("platform.categories")} />
      <QueryState query={q}>
        <Card>
          <ul className="divide-y divide-navy-100 text-sm">
            {q.data?.map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-2 py-1">
                <span>{c.parent ? "— " : ""}<span className="font-medium">{c.name_fr}</span> <span dir="rtl">{c.name_ar}</span> <bdi className="text-navy-500">{c.code}</bdi> {!c.is_active && <Badge>{t("platform.inactive")}</Badge>}</span>
                <Button variant="ghost" onClick={() => toggle.mutate(c)}>{c.is_active ? t("platform.deactivate") : t("platform.activate")}</Button>
              </li>
            ))}
          </ul>
        </Card>
      </QueryState>
      <Card>
        <h2 className="mb-2 font-bold text-navy">{t("platform.add_category")}</h2>
        <form className="grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <Field label={t("platform.code")} htmlFor="ct-code"><Input id="ct-code" dir="ltr" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
          <Field label={t("platform.parent")} htmlFor="ct-parent"><Select id="ct-parent" value={f.parent} onChange={(e) => setF({ ...f, parent: e.target.value })}><option value="">—</option>{q.data?.filter((c) => !c.parent).map((c) => <option key={c.code} value={c.code}>{c.name_fr}</option>)}</Select></Field>
          <Field label={t("sell_offers.name_fr")} htmlFor="ct-fr"><Input id="ct-fr" value={f.name_fr} onChange={(e) => setF({ ...f, name_fr: e.target.value })} /></Field>
          <Field label={t("sell_offers.name_ar")} htmlFor="ct-ar"><Input id="ct-ar" dir="rtl" value={f.name_ar} onChange={(e) => setF({ ...f, name_ar: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Button type="submit" loading={create.isPending}>{t("common.save")}</Button></div>
        </form>
        {(create.error || toggle.error) && <ErrorText error={create.error ?? toggle.error} />}
      </Card>
    </div>
  );
}

const OFFLINE_METHODS = ["ESPECES", "CHEQUE", "VIREMENT", "AUTRE"];

export function PlansAdminPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"requests" | "subscriptions" | "plans">("requests");
  const requests = usePaged<PlanRequest>(["admin-plan-requests"], "/api/v1/admin/plan-requests", { status: "PENDING" });
  const subs = usePaged<SubscriptionPeriod>(["admin-subscriptions"], "/api/v1/admin/subscriptions", {});
  const plans = useQuery({ queryKey: ["admin-plans"], queryFn: () => api.get<Plan[]>("/api/v1/admin/plans") });
  const [decide, setDecide] = useState<{ r: PlanRequest; decision: "ACTIVATE" | "REJECT" } | null>(null);
  const [form, setForm] = useState({ paid_at: todayLocal(), method: "VIREMENT", reference: "", reason: "" });
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/admin/plan-requests/{request_id}/decision", { decision: decide?.decision, ...form }, { request_id: decide?.r.id }),
    onSuccess: () => { setDecide(null); void qc.invalidateQueries({ queryKey: ["admin-plan-requests"] }); void qc.invalidateQueries({ queryKey: ["admin-subscriptions"] }); },
  });
  const [renew, setRenew] = useState<{ orgId: string; name: string } | null>(null);
  const [renewForm, setRenewForm] = useState({ plan_code: "essentiel", method: "ESPECES", reference: "" });
  const renewM = useMutation({
    mutationFn: () => api.post("/api/v1/admin/organizations/{org_id}/renew", renewForm, { org_id: renew?.orgId }),
    onSuccess: () => { setRenew(null); void qc.invalidateQueries({ queryKey: ["admin-subscriptions"] }); },
  });
  const updatePlan = useMutation({
    mutationFn: (p: { id: number; body: Partial<Plan> }) => api.patch("/api/v1/admin/plans/{plan_id}", p.body, { plan_id: p.id }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin-plans"] }),
  });
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title={t("platform.plans")} subtitle={t("platform.plans_help")} />
      <Tabs label={t("platform.plans")} value={tab} onChange={setTab} options={[{ value: "requests", label: t("platform.plan_requests"), count: requests.data?.count }, { value: "subscriptions", label: t("platform.subscriptions") }, { value: "plans", label: t("platform.plan_catalog") }]} />
      {tab === "requests" && (
        <QueryState query={requests} empty={requests.data?.count === 0 ? <EmptyState title={t("platform.nothing")} /> : undefined}>
          <ul className="flex flex-col gap-2">
            {requests.data?.results.map((r) => (
              <li key={r.id}>
                <Card className="flex flex-wrap items-center justify-between gap-2">
                  <span><span className="font-semibold">{r.organization.name}</span> → {r.plan.name} · <Money value={r.plan.monthly_price_millimes} /> · {formatDateTime(r.created_at, i18n.language)}{r.keep_offer_ids.length > 0 && ` · ${t("platform.keeps_offers", { n: r.keep_offer_ids.length })}`}</span>
                  <span className="flex gap-2"><Button onClick={() => { m.reset(); setDecide({ r, decision: "ACTIVATE" }); }}>{t("platform.activate_plan")}</Button><Button variant="danger" onClick={() => { m.reset(); setDecide({ r, decision: "REJECT" }); }}>{t("review.REJECT")}</Button></span>
                </Card>
              </li>
            ))}
          </ul>
        </QueryState>
      )}
      {tab === "subscriptions" && (
        <QueryState query={subs}>
          <ul className="flex flex-col gap-1 text-sm">
            {subs.data?.results.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-navy-100 bg-white p-2">
                <span><span className="font-semibold">{s.organization?.name}</span> · {s.plan.name} · {formatDate(s.starts_at, i18n.language)} → {formatDate(s.ends_at, i18n.language)} {s.expired && <Badge tone="danger">{t("plan.expired")}</Badge>}</span>
                <span className="flex items-center gap-2">{s.receipt && <span className="text-xs"><bdi>{s.receipt.number}</bdi></span>}{s.organization && <Button variant="secondary" onClick={() => { renewM.reset(); setRenew({ orgId: s.organization!.id, name: s.organization!.name }); }}>{t("plan.renew")}</Button>}</span>
              </li>
            ))}
          </ul>
        </QueryState>
      )}
      {tab === "plans" && (
        <QueryState query={plans}>
          <ul className="grid gap-2 sm:grid-cols-2">
            {plans.data?.map((p) => (
              <li key={p.id}>
                <Card>
                  <p className="font-semibold">{p.name} <bdi className="text-navy-500">{p.code}</bdi> {p.is_trial && <Badge tone="info">{t("platform.trial")}</Badge>} {!p.is_active && <Badge>{t("platform.inactive")}</Badge>}</p>
                  <p className="text-sm"><Money value={p.monthly_price_millimes} /> · {t("plan.limits", { offers: p.max_published_offers, members: p.max_active_members })} · {t("platform.days", { n: p.duration_days })}</p>
                  <Button className="mt-2" variant="ghost" onClick={() => updatePlan.mutate({ id: p.id, body: { is_active: !p.is_active } })}>{p.is_active ? t("platform.deactivate") : t("platform.activate")}</Button>
                </Card>
              </li>
            ))}
          </ul>
          {updatePlan.error && <ErrorText error={updatePlan.error} />}
        </QueryState>
      )}
      <Dialog open={!!decide} title={decide?.decision === "ACTIVATE" ? t("platform.activate_plan") : t("review.REJECT")} onClose={() => setDecide(null)} footer={<><Button variant="secondary" onClick={() => setDecide(null)}>{t("common.cancel")}</Button><Button loading={m.isPending} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
        {decide?.decision === "ACTIVATE" ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm">{t("platform.activate_help")} <Money value={decide.r.plan.monthly_price_millimes} strong /></p>
            <Field label={t("orders.payment_date")} htmlFor="pa-d"><Input id="pa-d" type="date" max={todayLocal()} value={form.paid_at} onChange={(e) => setForm({ ...form, paid_at: e.target.value })} /></Field>
            <Field label={t("orders.payment_method")} htmlFor="pa-m"><Select id="pa-m" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })}>{OFFLINE_METHODS.map((v) => <option key={v} value={v}>{t(`payment_method.${v}`)}</option>)}</Select></Field>
            <Field label={t("orders.payment_reference")} htmlFor="pa-r"><Input id="pa-r" value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
          </div>
        ) : <Field label={t("orders.reason")} htmlFor="pa-why"><Textarea id="pa-why" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>}
        {m.error && <div className="mt-2"><ErrorText error={m.error} /></div>}
      </Dialog>
      <Dialog open={!!renew} title={`${t("plan.renew")} · ${renew?.name ?? ""}`} onClose={() => setRenew(null)} footer={<><Button variant="secondary" onClick={() => setRenew(null)}>{t("common.cancel")}</Button><Button loading={renewM.isPending} onClick={() => renewM.mutate()}>{t("common.confirm")}</Button></>}>
        <div className="flex flex-col gap-2">
          <Field label={t("plan.current")} htmlFor="rn-p"><Select id="rn-p" value={renewForm.plan_code} onChange={(e) => setRenewForm({ ...renewForm, plan_code: e.target.value })}>{plans.data?.filter((p) => !p.is_trial && p.is_active).map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}</Select></Field>
          <Field label={t("orders.payment_method")} htmlFor="rn-m"><Select id="rn-m" value={renewForm.method} onChange={(e) => setRenewForm({ ...renewForm, method: e.target.value })}>{OFFLINE_METHODS.map((v) => <option key={v} value={v}>{t(`payment_method.${v}`)}</option>)}</Select></Field>
          <Field label={t("orders.payment_reference")} htmlFor="rn-r"><Input id="rn-r" value={renewForm.reference} onChange={(e) => setRenewForm({ ...renewForm, reference: e.target.value })} /></Field>
          {renewM.error && <ErrorText error={renewM.error} />}
        </div>
      </Dialog>
    </div>
  );
}

export function AdminOrdersPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("SHIPPED");
  const query = usePaged<OrderSummary>(["admin-orders", status, page], "/api/v1/admin/orders", { status: status === "all" ? undefined : status, page });
  const [target, setTarget] = useState<OrderSummary | null>(null);
  const [reason, setReason] = useState("");
  const m = useMutation({
    mutationFn: () => api.post("/api/v1/admin/orders/{order_id}/delivery-failed", { reason, version: target?.version }, { order_id: target?.id }),
    onSuccess: () => { setTarget(null); setReason(""); void qc.invalidateQueries({ queryKey: ["admin-orders"] }); },
  });
  return (
    <div>
      <PageHeader title={t("platform.orders")} subtitle={t("platform.orders_help")} />
      <Tabs label={t("platform.orders")} value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={["SHIPPED", "SUBMITTED", "DELIVERED", "COMPLETED", "CANCELLED", "all"].map((v) => ({ value: v, label: v === "all" ? t("orders.groups.all") : t(`order_status.${v}`) }))} />
      <QueryState query={query} empty={query.data?.count === 0 ? <EmptyState title={t("platform.nothing")} /> : undefined}>
        <ul className="flex flex-col gap-2">
          {query.data?.results.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-navy-100 bg-white p-3 text-sm">
              <span><bdi className="font-semibold">{o.reference}</bdi> · {o.buyer_name} → {o.seller_name} · {formatDateTime(o.submitted_at, i18n.language)}</span>
              <span className="flex items-center gap-2"><OrderStatusBadge status={o.status} /><Money value={o.total_millimes} />{o.status === "SHIPPED" && <Button variant="danger" onClick={() => { m.reset(); setTarget(o); }}>{t("order_actions.admin_delivery_failed")}</Button>}</span>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={setPage} />
      </QueryState>
      <Dialog open={!!target} title={t("order_actions.admin_delivery_failed")} onClose={() => setTarget(null)} footer={<><Button variant="secondary" onClick={() => setTarget(null)}>{t("common.cancel")}</Button><Button variant="danger" loading={m.isPending} disabled={reason.trim().length < 3} onClick={() => m.mutate()}>{t("common.confirm")}</Button></>}>
        <p className="mb-2 text-sm">{t("order_actions_help.admin_delivery_failed")}</p>
        <Field label={t("orders.reason")} htmlFor="adf"><Textarea id="adf" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        {m.error && <div className="mt-2"><ErrorText error={m.error} /></div>}
      </Dialog>
    </div>
  );
}

export function AuditPage() {
  const { t, i18n } = useTranslation();
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({ action: "", actor: "" });
  const query = usePaged<AuditEntry>(["admin-audit", page, filters], "/api/v1/admin/audit-logs", { page, ...filters });
  return (
    <div>
      <PageHeader title={t("platform.audit")} subtitle={t("platform.audit_help")} />
      <form className="mb-3 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); const d = new FormData(e.currentTarget); setFilters({ action: String(d.get("action") ?? ""), actor: String(d.get("actor") ?? "") }); setPage(1); }}>
        <label className="sr-only" htmlFor="au-a">{t("platform.action")}</label><Input id="au-a" name="action" placeholder={t("platform.action")} />
        <label className="sr-only" htmlFor="au-u">{t("platform.actor")}</label><Input id="au-u" name="actor" placeholder={t("platform.actor")} />
        <Button type="submit" variant="secondary">{t("common.search")}</Button>
      </form>
      <QueryState query={query}>
        <div className="overflow-x-auto rounded-xl border border-navy-100 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-canvas text-xs text-navy-500"><tr><th className="p-2 text-start">{t("platform.date")}</th><th className="p-2 text-start">{t("platform.action")}</th><th className="p-2 text-start">{t("platform.actor")}</th><th className="p-2 text-start">{t("platform.target")}</th><th className="p-2 text-start">{t("platform.details")}</th></tr></thead>
            <tbody className="divide-y divide-navy-100">
              {query.data?.results.map((a) => (
                <tr key={a.id}>
                  <td className="p-2 text-xs">{formatDateTime(a.created_at, i18n.language)}</td>
                  <td className="p-2 font-medium">{a.action}</td>
                  <td className="p-2">{a.actor ?? "StockLink"}</td>
                  <td className="p-2 text-xs">{a.target_type} <bdi>{a.target_id.slice(0, 8)}</bdi>{a.organization ? ` · ${a.organization}` : ""}</td>
                  <td className="p-2 text-xs">{a.public_reason}{a.internal_note && <span className="block text-navy-500">{a.internal_note}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={setPage} />
      </QueryState>
    </div>
  );
}

interface EmailRow { id: number; event_type: string; recipient: string; subject: string; status: string; attempts: number; last_error: string; created_at: string; sent_at: string | null }

export function EmailsPage() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(1);
  const query = usePaged<EmailRow>(["admin-emails", status, page], "/api/v1/admin/emails", { status: status === "all" ? undefined : status, page });
  const retry = useMutation({ mutationFn: () => api.post<{ requeued: number }>("/api/v1/admin/emails"), onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin-emails"] }) });
  return (
    <div>
      <PageHeader title={t("platform.emails")} subtitle={t("platform.emails_help")} actions={<Button variant="secondary" loading={retry.isPending} onClick={() => retry.mutate()}>{t("platform.retry_failed")}</Button>} />
      {retry.data && <div className="mb-2"><Alert tone="ok">{t("platform.requeued", { n: retry.data.requeued })}</Alert></div>}
      <Tabs label={t("platform.emails")} value={status} onChange={(v) => { setStatus(v); setPage(1); }} options={["all", "PENDING", "SENT", "FAILED"].map((v) => ({ value: v, label: v === "all" ? t("orders.groups.all") : t(`email_status.${v}`) }))} />
      <QueryState query={query}>
        <ul className="flex flex-col gap-1 text-sm">
          {query.data?.results.map((e) => (
            <li key={e.id} className="rounded-lg border border-navy-100 bg-white p-2">
              <p><Badge tone={e.status === "SENT" ? "ok" : e.status === "FAILED" ? "danger" : "warn"}>{t(`email_status.${e.status}`, { defaultValue: e.status })}</Badge> <span className="font-medium">{e.subject}</span> → {e.recipient}</p>
              <p className="text-xs text-navy-500">{e.event_type} · {formatDateTime(e.created_at, i18n.language)} · {t("platform.attempts", { n: e.attempts })}{e.last_error ? ` · ${e.last_error}` : ""}</p>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={query.data?.num_pages ?? 1} onPage={setPage} />
      </QueryState>
    </div>
  );
}
