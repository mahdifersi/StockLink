import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, fileUrl } from "@/api/client";
import type { IncidentSummary, Page } from "@/api/types";
import { Badge, Button, Card, EmptyState, ErrorText, Field, Input, PageHeader, Pagination, QueryState, Tabs, Textarea } from "@/components/ui";
import { formatDateTime } from "@/lib/format";
import { INCIDENT_TONE } from "@/lib/labels";

export type IncidentScope = "buy" | "sell" | "platform";

export interface IncidentDetail extends IncidentSummary {
  description: string; decision: string; side: string; order_reference: string; buyer_name: string; seller_name: string;
  lines: { order_item_id: number; sku: string; name_fr: string; qty: number; shipped_qty: number; returned_qty: number }[];
  messages: { id: number; body: string; author: string; author_organization: string; created_at: string }[];
  attachments: { id: string; original_name: string; size: number }[];
  actions: string[];
}

export function IncidentsPage({ scope }: { scope: IncidentScope }) {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "OPEN,IN_REVIEW";
  const page = Number(params.get("page") ?? "1");
  const q = useQuery({
    queryKey: ["incidents", scope, status, page],
    queryFn: () => api.get<Page<IncidentSummary>>("/api/v1/incidents", {}, { status: status === "all" ? undefined : status, page, scope: scope === "platform" ? "platform" : undefined }),
    placeholderData: keepPreviousData,
  });
  return (
    <div>
      <PageHeader title={t("incidents.title")} />
      <Tabs label={t("incidents.filter")} value={status} onChange={(v) => setParams({ status: v })} options={[
        { value: "OPEN,IN_REVIEW", label: t("incidents.groups.open") },
        { value: "RESOLVED", label: t("incident_status.RESOLVED") },
        { value: "CLOSED", label: t("incident_status.CLOSED") },
        { value: "all", label: t("orders.groups.all") },
      ]} />
      <QueryState query={q} empty={q.data?.count === 0 ? <EmptyState title={t("incidents.none")} /> : undefined}>
        <ul className="flex flex-col gap-2">
          {q.data?.results.map((i) => (
            <li key={i.id}>
              <Link to={`/${scope}/incidents/${i.id}`} className="flex flex-col gap-1 rounded-xl border border-navy-100 bg-white p-3 hover:border-petrol sm:flex-row sm:items-center sm:justify-between">
                <span><span className="font-semibold">{t(`incident_kind.${i.kind}`)}</span> · <bdi>{i.order_reference}</bdi> · {scope === "buy" ? i.seller_name : scope === "sell" ? i.buyer_name : `${i.buyer_name} → ${i.seller_name}`}</span>
                <span className="flex items-center gap-2 text-xs">{i.admin_intervention && <Badge tone="info">{t("incidents.admin")}</Badge>}<Badge tone={INCIDENT_TONE[i.status]}>{t(`incident_status.${i.status}`)}</Badge>{formatDateTime(i.created_at, i18n.language)}</span>
              </Link>
            </li>
          ))}
        </ul>
        <Pagination page={page} numPages={q.data?.num_pages ?? 1} onPage={(p) => setParams({ status, page: String(p) })} />
      </QueryState>
    </div>
  );
}

export function IncidentDetailPage({ scope }: { scope: IncidentScope }) {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const key = ["incident", id];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<IncidentDetail>("/api/v1/incidents/{incident_id}", { incident_id: id }), refetchInterval: 30_000 });
  const [decision, setDecision] = useState("");
  const [body, setBody] = useState("");
  const act = useMutation({
    mutationFn: (action: string) => api.post<IncidentDetail>("/api/v1/incidents/{incident_id}", { action, decision, version: q.data?.version }, { incident_id: id }),
    onSuccess: (d) => { qc.setQueryData(key, d); setDecision(""); void qc.invalidateQueries({ queryKey: ["incidents"] }); },
    onError: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const send = useMutation({
    mutationFn: () => api.post<IncidentDetail>("/api/v1/incidents/{incident_id}/messages", { body }, { incident_id: id }),
    onSuccess: (d) => { qc.setQueryData(key, d); setBody(""); },
  });
  const upload = useMutation({
    mutationFn: (file: File) => { const f = new FormData(); f.append("file", file); return api.upload("/api/v1/incidents/{incident_id}/attachments", f, { incident_id: id }); },
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
  });
  const inc = q.data;
  const orderLink = scope === "platform" ? null : `/${scope}/orders/${inc?.order_id}`;
  return (
    <QueryState query={q}>
      {inc && (
        <div className="mx-auto flex max-w-3xl flex-col gap-4">
          <PageHeader title={`${t(`incident_kind.${inc.kind}`)} — ${inc.order_reference}`} subtitle={<span className="flex items-center gap-2"><Badge tone={INCIDENT_TONE[inc.status]}>{t(`incident_status.${inc.status}`)}</Badge>{inc.buyer_name} → {inc.seller_name}</span>}
            actions={orderLink && <Link className="text-sm font-semibold text-petrol underline" to={orderLink}>{t("incidents.see_order")}</Link>} />
          <Card>
            <p className="whitespace-pre-wrap text-sm">{inc.description}</p>
            {inc.lines.length > 0 && (
              <ul className="mt-2 text-sm">{inc.lines.map((l) => <li key={l.order_item_id}><bdi>{l.sku}</bdi> {l.name_fr} — {t("incidents.line_qty", { qty: l.qty, shipped: l.shipped_qty })}{l.returned_qty ? ` · ${t("orders.returned", { n: l.returned_qty })}` : ""}</li>)}</ul>
            )}
            {inc.decision && <p className="mt-2 rounded-lg bg-canvas p-2 text-sm"><span className="font-semibold">{t("incidents.decision")}:</span> {inc.decision}</p>}
          </Card>
          {inc.actions.length > 0 && (
            <Card>
              <Field label={t("incidents.decision")} htmlFor="decision" hint={t("incidents.decision_help")}><Textarea id="decision" rows={2} value={decision} onChange={(e) => setDecision(e.target.value)} /></Field>
              {act.error && <div className="mt-2"><ErrorText error={act.error} /></div>}
              <div className="mt-2 flex flex-wrap gap-2">
                {inc.actions.map((a) => <Button key={a} variant={a === "resolve" ? "primary" : "secondary"} loading={act.isPending && act.variables === a} disabled={act.isPending} onClick={() => act.mutate(a)}>{t(`incident_actions.${a}`)}</Button>)}
              </div>
            </Card>
          )}
          <Card>
            <h2 className="mb-2 font-bold text-navy">{t("incidents.attachments")}</h2>
            {inc.attachments.length === 0 ? <p className="text-sm text-navy-500">—</p> : (
              <ul className="text-sm">{inc.attachments.map((a) => <li key={a.id}><a className="text-petrol underline" href={fileUrl("/api/v1/incidents/{incident_id}/attachments/{attachment_id}", { incident_id: inc.id, attachment_id: a.id })}>{a.original_name}</a> · {Math.ceil(a.size / 1024)} Ko</li>)}</ul>
            )}
            {scope !== "platform" && (
              <div className="mt-2">
                <label htmlFor="att" className="text-sm font-medium">{t("incidents.add_file")}</label>
                <Input id="att" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
                <p className="text-xs text-navy-500">{t("incidents.file_help")}</p>
                {upload.error && <ErrorText error={upload.error} />}
              </div>
            )}
          </Card>
          <Card>
            <h2 className="mb-2 font-bold text-navy">{t("orders.messages")}</h2>
            <ul className="mb-2 flex flex-col gap-2">
              {inc.messages.map((m) => <li key={m.id} className="rounded-lg bg-canvas p-2 text-sm"><p className="whitespace-pre-wrap">{m.body}</p><p className="text-xs text-navy-500">{m.author} · {m.author_organization} · {formatDateTime(m.created_at, i18n.language)}</p></li>)}
            </ul>
            {inc.status !== "CLOSED" && (
              <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (body.trim()) send.mutate(); }}>
                <label htmlFor="imsg" className="sr-only">{t("orders.message")}</label>
                <Textarea id="imsg" rows={2} value={body} onChange={(e) => setBody(e.target.value)} />
                {send.error && <ErrorText error={send.error} />}
                <div><Button type="submit" loading={send.isPending} disabled={!body.trim()}>{t("orders.send")}</Button></div>
              </form>
            )}
          </Card>
        </div>
      )}
    </QueryState>
  );
}
