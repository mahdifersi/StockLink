import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";

import { api } from "@/api/client";
import type { Organization } from "@/api/types";
import { Alert, Badge, Button, Card, ErrorText, Field, Input, PageHeader, QueryState, Select } from "@/components/ui";
import { applyServerErrors } from "@/lib/forms";
import { ORG_TONE } from "@/lib/labels";
import { useGovernorates } from "@/lib/reference";
import { homePath, useSession } from "@/lib/session";

type FormValues = Pick<Organization, "legal_name" | "display_name" | "phone" | "governorate" | "city" | "address_line" | "business_id">;

export function OnboardingPage() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useSession();
  const qc = useQueryClient();
  const org = useQuery({ queryKey: ["organization"], queryFn: () => api.get<Organization>("/api/v1/organization"), enabled: !!me?.active_organization });
  const govs = useGovernorates();
  const form = useForm<FormValues>();
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (org.data) form.reset({ legal_name: org.data.legal_name, display_name: org.data.display_name, phone: org.data.phone, governorate: org.data.governorate, city: org.data.city, address_line: org.data.address_line, business_id: org.data.business_id });
  }, [org.data, form]);
  const resend = useMutation({ mutationFn: () => api.post("/api/v1/auth/resend-verification") });
  const submit = useMutation({
    mutationFn: () => api.post<Organization>("/api/v1/organization/submit"),
    onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["organization"] }); await refresh(); },
  });
  const upload = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append("file", file); return api.upload("/api/v1/organization/documents", fd); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["organization"] }),
  });
  if (!me?.authenticated) return <Navigate to="/login" replace />;
  if (!me.active_organization) return <Navigate to={homePath(me)} replace />;
  const status = me.active_organization.status;
  if (status === "APPROVED" || status === "SUSPENDED") return <Navigate to={homePath(me)} replace />;
  const editable = status === "DRAFT" || status === "REJECTED";
  const onSave = form.handleSubmit(async (values) => {
    setError(null);
    setSaved(false);
    try {
      await api.patch<Organization>("/api/v1/organization", values);
      await qc.invalidateQueries({ queryKey: ["organization"] });
      await refresh();
      setSaved(true);
    } catch (e) {
      if (!applyServerErrors(e, form.setError, (c) => t(`codes.${c}`, { defaultValue: c }))) setError(e);
    }
  });
  const missing = org.data?.missing_fields ?? [];
  const errs = form.formState.errors;
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <PageHeader title={t("onboarding.title")} subtitle={<span className="inline-flex items-center gap-2">{t("onboarding.status")} <Badge tone={ORG_TONE[status]}>{t(`org_status.${status}`)}</Badge></span>} />
      {!me.user?.email_verified && (
        <div className="mb-4"><Alert tone="warn" title={t("onboarding.verify_email")} action={<Button variant="secondary" loading={resend.isPending} onClick={() => resend.mutate()}>{resend.isSuccess ? t("onboarding.resent") : t("onboarding.resend")}</Button>}>{t("onboarding.verify_email_help", { email: me.user?.email })}</Alert></div>
      )}
      {status === "PENDING_REVIEW" && <Alert tone="info" title={t("onboarding.pending_title")}>{t("onboarding.pending")}</Alert>}
      {status === "REJECTED" && <div className="mb-4"><Alert tone="danger" title={t("onboarding.rejected_title")}>{me.active_organization.public_reason}<br />{t("onboarding.rejected_help")}</Alert></div>}
      <QueryState query={org}>
        {editable && (
          <form onSubmit={onSave} className="flex flex-col gap-4" noValidate>
            <Card className="grid gap-3 sm:grid-cols-2">
              <h2 className="text-lg font-bold text-navy sm:col-span-2">{t("register.step", { n: 3, total: 3 })} — {t("onboarding.company")}</h2>
              <Field label={t("org.legal_name")} htmlFor="legal_name" error={errs.legal_name?.message}><Input id="legal_name" invalid={!!errs.legal_name} {...form.register("legal_name")} /></Field>
              <Field label={t("org.display_name")} htmlFor="display_name" error={errs.display_name?.message}><Input id="display_name" {...form.register("display_name")} /></Field>
              <Field label={t("org.phone")} htmlFor="phone" hint={t("org.phone_hint")} error={errs.phone?.message}><Input id="phone" type="tel" dir="ltr" autoComplete="tel" invalid={!!errs.phone} {...form.register("phone")} /></Field>
              <Field label={t("org.business_id")} htmlFor="business_id" error={errs.business_id?.message}><Input id="business_id" dir="ltr" invalid={!!errs.business_id} {...form.register("business_id")} /></Field>
              <Field label={t("org.governorate")} htmlFor="governorate" error={errs.governorate?.message}>
                <Select id="governorate" invalid={!!errs.governorate} {...form.register("governorate")}>
                  <option value="">{t("common.choose")}</option>
                  {(govs.data ?? []).map((g) => <option key={g.code} value={g.code}>{i18n.language === "ar" ? g.name_ar : g.name_fr}</option>)}
                </Select>
              </Field>
              <Field label={t("org.city")} htmlFor="city" error={errs.city?.message}><Input id="city" invalid={!!errs.city} {...form.register("city")} /></Field>
              <div className="sm:col-span-2"><Field label={t("org.address")} htmlFor="address_line" error={errs.address_line?.message}><Input id="address_line" invalid={!!errs.address_line} {...form.register("address_line")} /></Field></div>
              <div className="sm:col-span-2 flex flex-wrap items-center gap-2">
                <Button type="submit" variant="secondary" loading={form.formState.isSubmitting}>{t("common.save")}</Button>
                {saved && <span role="status" className="text-sm text-ok">✓ {t("common.saved")}</span>}
              </div>
              <div className="sm:col-span-2"><ErrorText error={error} /></div>
            </Card>
            {me.active_organization.kind === "WHOLESALER" && (
              <Card>
                <h2 className="mb-2 text-lg font-bold text-navy">{t("onboarding.documents")}</h2>
                <p className="mb-2 text-sm text-navy-500">{t("onboarding.documents_help")}</p>
                <ul className="mb-2 text-sm">{(org.data?.documents ?? []).map((d) => <li key={d.id}>📄 {d.original_name}</li>)}</ul>
                <label className="inline-flex min-h-touch cursor-pointer items-center rounded-lg border border-navy-100 px-4 text-sm font-semibold text-navy">
                  {t("onboarding.upload")}
                  <input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" className="sr-only" onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])} />
                </label>
                {upload.isPending && <span className="ms-2 text-sm">{t("common.loading")}</span>}
                <ErrorText error={upload.error} />
              </Card>
            )}
            <Card>
              {missing.length > 0 ? (
                <Alert tone="warn" title={t("onboarding.missing")}>{missing.map((m) => t(`onboarding.field_${m}`)).join(", ")}</Alert>
              ) : <p className="text-sm text-ok">✓ {t("onboarding.complete")}</p>}
              <div className="mt-3"><Button disabled={missing.length > 0 || !me.user?.email_verified} loading={submit.isPending} onClick={() => submit.mutate()}>{t("onboarding.submit")}</Button></div>
              <ErrorText error={submit.error} />
            </Card>
          </form>
        )}
      </QueryState>
    </div>
  );
}
