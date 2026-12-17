import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import type { Address, Invitation, Member, Organization, Role } from "@/api/types";
import { Alert, Badge, Button, Card, Dialog, ErrorText, Field, Input, PageHeader, QueryState, Select } from "@/components/ui";
import { formatDate, formatDateTime } from "@/lib/format";
import { ORG_TONE } from "@/lib/labels";
import { govName, useGovernorates } from "@/lib/reference";
import { useSession } from "@/lib/session";

export function AccountPage() {
  const { t } = useTranslation();
  const { org, can } = useSession();
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <PageHeader title={t("account.title")} />
      <OrganizationCard />
      {org?.kind === "RETAILER" && can("addresses.manage") && <AddressesCard />}
      {can("team.manage") && <TeamCard />}
      <ProfileCard />
      <PasswordCard />
    </div>
  );
}

function OrganizationCard() {
  const { t, i18n } = useTranslation();
  const gov = useGovernorates();
  const q = useQuery({ queryKey: ["organization"], queryFn: () => api.get<Organization>("/api/v1/organization") });
  const o = q.data;
  return (
    <Card>
      <QueryState query={q}>
        {o && (
          <>
            <div className="mb-2 flex items-center justify-between gap-2"><h2 className="font-bold text-navy">{o.display_name}</h2><Badge tone={ORG_TONE[o.status]}>{t(`org_status.${o.status}`)}</Badge></div>
            <dl className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
              <dt className="text-navy-500">{t("register.legal_name")}</dt><dd>{o.legal_name}</dd>
              <dt className="text-navy-500">{t("register.business_id")}</dt><dd><bdi>{o.business_id}</bdi></dd>
              <dt className="text-navy-500">{t("register.phone")}</dt><dd><bdi dir="ltr">{o.phone}</bdi></dd>
              <dt className="text-navy-500">{t("register.address")}</dt><dd>{o.address_line}, {o.city}, {govName(gov.data, o.governorate, i18n.language)}</dd>
              {o.approved_at && <><dt className="text-navy-500">{t("account.approved_at")}</dt><dd>{formatDate(o.approved_at, i18n.language)}</dd></>}
            </dl>
            {o.public_reason && <div className="mt-2"><Alert tone={o.status === "APPROVED" ? "info" : "warn"} title={t("account.platform_message")}>{o.public_reason}</Alert></div>}
            {["DRAFT", "REJECTED"].includes(o.status) && <Link className="mt-2 inline-block text-sm font-semibold text-petrol underline" to="/onboarding">{t("account.complete_file")}</Link>}
          </>
        )}
      </QueryState>
    </Card>
  );
}

const EMPTY_ADDRESS = { label: "", recipient_name: "", phone: "", governorate: "TUNIS", city: "", line: "", is_default: false };

function AddressesCard() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const gov = useGovernorates();
  const q = useQuery({ queryKey: ["addresses"], queryFn: () => api.get<Address[]>("/api/v1/organization/addresses") });
  const [edit, setEdit] = useState<(typeof EMPTY_ADDRESS & { id?: string }) | null>(null);
  const save = useMutation({
    mutationFn: () => {
      if (!edit) throw new Error("no address");
      const { id, ...body } = edit;
      return id ? api.patch("/api/v1/organization/addresses/{address_id}", body, { address_id: id }) : api.post("/api/v1/organization/addresses", body);
    },
    onSuccess: () => { setEdit(null); void qc.invalidateQueries({ queryKey: ["addresses"] }); void qc.invalidateQueries({ queryKey: ["cart"] }); },
  });
  const archive = useMutation({
    mutationFn: (id: string) => api.del("/api/v1/organization/addresses/{address_id}", { address_id: id }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["addresses"] }),
  });
  return (
    <Card>
      <div className="mb-2 flex items-center justify-between"><h2 className="font-bold text-navy">{t("account.addresses")}</h2><Button variant="secondary" onClick={() => { save.reset(); setEdit({ ...EMPTY_ADDRESS }); }}>{t("account.add_address")}</Button></div>
      <QueryState query={q}>
        {q.data?.length === 0 && <p className="text-sm text-navy-500">{t("account.no_address")}</p>}
        <ul className="divide-y divide-navy-100">
          {q.data?.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span><span className="font-semibold">{a.label}</span> {a.is_default && <Badge tone="info">{t("account.default")}</Badge>}<br />{a.recipient_name} · <bdi dir="ltr">{a.phone}</bdi> · {a.line}, {a.city}, {govName(gov.data, a.governorate, i18n.language)}</span>
              <span className="flex gap-2">
                <Button variant="secondary" onClick={() => { save.reset(); setEdit({ id: a.id, label: a.label, recipient_name: a.recipient_name, phone: a.phone, governorate: a.governorate, city: a.city, line: a.line, is_default: a.is_default }); }}>{t("common.edit")}</Button>
                <Button variant="ghost" onClick={() => archive.mutate(a.id)} disabled={archive.isPending}>{t("account.archive")}</Button>
              </span>
            </li>
          ))}
        </ul>
      </QueryState>
      <Dialog open={!!edit} title={edit?.id ? t("common.edit") : t("account.add_address")} onClose={() => setEdit(null)} footer={<><Button variant="secondary" onClick={() => setEdit(null)}>{t("common.cancel")}</Button><Button loading={save.isPending} onClick={() => save.mutate()}>{t("common.save")}</Button></>}>
        {edit && (
          <div className="flex flex-col gap-2">
            {(["label", "recipient_name", "phone", "city", "line"] as const).map((k) => (
              <Field key={k} label={t(`address.${k}`)} htmlFor={`addr-${k}`}><Input id={`addr-${k}`} value={edit[k]} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} dir={k === "phone" ? "ltr" : undefined} inputMode={k === "phone" ? "tel" : undefined} /></Field>
            ))}
            <Field label={t("address.governorate")} htmlFor="addr-gov"><Select id="addr-gov" value={edit.governorate} onChange={(e) => setEdit({ ...edit, governorate: e.target.value })}>{gov.data?.map((g) => <option key={g.code} value={g.code}>{i18n.language === "ar" ? g.name_ar : g.name_fr}</option>)}</Select></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.is_default} onChange={(e) => setEdit({ ...edit, is_default: e.target.checked })} /> {t("account.make_default")}</label>
            {save.error && <ErrorText error={save.error} />}
          </div>
        )}
      </Dialog>
    </Card>
  );
}

export function TeamCard() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const { org, me } = useSession();
  const roles: Role[] = org?.kind === "WHOLESALER" ? ["OWNER", "SALES", "WAREHOUSE"] : ["OWNER", "BUYER"];
  const q = useQuery({ queryKey: ["members"], queryFn: () => api.get<{ members: Member[]; invitations: Invitation[] }>("/api/v1/organization/members") });
  const [invite, setInvite] = useState({ email: "", role: roles[1] });
  const [confirmRevoke, setConfirmRevoke] = useState<Member | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["members"] });
  const send = useMutation({ mutationFn: () => api.post("/api/v1/organization/invitations", invite), onSuccess: () => { setInvite({ ...invite, email: "" }); refresh(); } });
  const revokeInv = useMutation({ mutationFn: (id: string) => api.post("/api/v1/organization/invitations/{invitation_id}/revoke", {}, { invitation_id: id }), onSuccess: refresh });
  const revoke = useMutation({ mutationFn: (id: number) => api.post("/api/v1/organization/members/{membership_id}/revoke", {}, { membership_id: id }), onSuccess: () => { setConfirmRevoke(null); refresh(); } });
  const role = useMutation({ mutationFn: (p: { id: number; role: Role }) => api.patch("/api/v1/organization/members/{membership_id}", { role: p.role }, { membership_id: p.id }), onSuccess: refresh });
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("team.title")}</h2>
      <QueryState query={q}>
        {(role.error || revokeInv.error) && <ErrorText error={role.error ?? revokeInv.error} />}
        <ul className="mb-3 divide-y divide-navy-100">
          {q.data?.members.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span><span className="font-semibold">{m.full_name || m.email}</span> <span className="text-navy-500">{m.email}</span> {m.status !== "ACTIVE" && <Badge tone="warn">{t(`member_status.${m.status}`)}</Badge>}</span>
              <span className="flex items-center gap-2">
                <label className="sr-only" htmlFor={`role-${m.id}`}>{t("team.role")}</label>
                <Select id={`role-${m.id}`} value={m.role} disabled={m.status !== "ACTIVE" || role.isPending} onChange={(e) => role.mutate({ id: m.id, role: e.target.value as Role })}>{roles.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}</Select>
                {m.status === "ACTIVE" && m.email !== me?.user?.email && <Button variant="ghost" onClick={() => { revoke.reset(); setConfirmRevoke(m); }}>{t("team.revoke")}</Button>}
              </span>
            </li>
          ))}
        </ul>
        {q.data && q.data.invitations.length > 0 && (
          <>
            <h3 className="mb-1 text-sm font-semibold">{t("team.pending")}</h3>
            <ul className="mb-3 text-sm">
              {q.data.invitations.map((i) => <li key={i.id} className="flex items-center justify-between gap-2 py-1"><span>{i.email} · {t(`roles.${i.role}`)} · {i.expired ? <Badge tone="danger">{t("team.expired")}</Badge> : t("team.expires", { date: formatDateTime(i.expires_at, i18n.language) })}</span><Button variant="ghost" onClick={() => revokeInv.mutate(i.id)}>{t("team.cancel_invite")}</Button></li>)}
            </ul>
          </>
        )}
      </QueryState>
      <form className="flex flex-col gap-2 sm:flex-row sm:items-end" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        <Field label={t("auth.email")} htmlFor="inv-email"><Input id="inv-email" type="email" required value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></Field>
        <Field label={t("team.role")} htmlFor="inv-role"><Select id="inv-role" value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value as Role })}>{roles.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}</Select></Field>
        <Button type="submit" loading={send.isPending}>{t("team.invite")}</Button>
      </form>
      {send.error && <div className="mt-2"><ErrorText error={send.error} /></div>}
      {send.isSuccess && <p className="mt-2 text-sm text-ok" role="status">{t("team.invite_sent")}</p>}
      <Dialog open={!!confirmRevoke} title={t("team.revoke")} onClose={() => setConfirmRevoke(null)} footer={<><Button variant="secondary" onClick={() => setConfirmRevoke(null)}>{t("common.cancel")}</Button><Button variant="danger" loading={revoke.isPending} onClick={() => confirmRevoke && revoke.mutate(confirmRevoke.id)}>{t("common.confirm")}</Button></>}>
        <p className="text-sm">{t("team.revoke_help", { name: confirmRevoke?.full_name || confirmRevoke?.email })}</p>
        {revoke.error && <div className="mt-2"><ErrorText error={revoke.error} /></div>}
      </Dialog>
    </Card>
  );
}

function ProfileCard() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useSession();
  const [form, setForm] = useState({ first_name: me?.user?.first_name ?? "", last_name: me?.user?.last_name ?? "", preferred_language: me?.user?.preferred_language ?? "fr" });
  const m = useMutation({
    mutationFn: () => api.patch("/api/v1/me", form),
    onSuccess: () => { localStorage.setItem("stocklink.lang", form.preferred_language); void i18n.changeLanguage(form.preferred_language); void refresh(); },
  });
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("account.profile")}</h2>
      <p className="mb-2 text-sm text-navy-500">{me?.user?.email}</p>
      <form className="grid gap-2 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
        <Field label={t("register.first_name")} htmlFor="pf-first"><Input id="pf-first" value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} /></Field>
        <Field label={t("register.last_name")} htmlFor="pf-last"><Input id="pf-last" value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} /></Field>
        <Field label={t("account.language")} htmlFor="pf-lang"><Select id="pf-lang" value={form.preferred_language} onChange={(e) => setForm({ ...form, preferred_language: e.target.value as "fr" | "ar" })}><option value="fr">Français</option><option value="ar">العربية</option></Select></Field>
        <div className="sm:col-span-3"><Button type="submit" loading={m.isPending}>{t("common.save")}</Button>{m.isSuccess && <span className="ms-2 text-sm text-ok" role="status">{t("common.saved")}</span>}</div>
      </form>
      {m.error && <ErrorText error={m.error} />}
    </Card>
  );
}

function PasswordCard() {
  const { t } = useTranslation();
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const m = useMutation({ mutationFn: () => api.post("/api/v1/auth/change-password", form), onSuccess: () => setForm({ current_password: "", new_password: "" }) });
  return (
    <Card>
      <h2 className="mb-2 font-bold text-navy">{t("account.password")}</h2>
      <form className="grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
        <Field label={t("account.current_password")} htmlFor="pw-cur"><Input id="pw-cur" type="password" autoComplete="current-password" required value={form.current_password} onChange={(e) => setForm({ ...form, current_password: e.target.value })} /></Field>
        <Field label={t("account.new_password")} htmlFor="pw-new" hint={t("register.password_help")}><Input id="pw-new" type="password" autoComplete="new-password" required minLength={10} value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Button type="submit" loading={m.isPending}>{t("account.change_password")}</Button>{m.isSuccess && <span className="ms-2 text-sm text-ok" role="status">{t("common.saved")}</span>}</div>
      </form>
      {m.error && <ErrorText error={m.error} />}
    </Card>
  );
}
