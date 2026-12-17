import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";

import { api, ApiError } from "@/api/client";
import type { Me } from "@/api/types";
import { Alert, Button, Card, ErrorText, Field, Input, Spinner } from "@/components/ui";
import { applyServerErrors } from "@/lib/forms";
import { homePath, replaceSession, useSession } from "@/lib/session";

function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-md px-4 py-10">
      <Card>
        <h1 className="mb-4 text-xl font-bold text-navy">{title}</h1>
        {children}
      </Card>
    </div>
  );
}

export function LoginPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const schema = z.object({ email: z.string().email(t("validation.email")), password: z.string().min(1, t("validation.required")) });
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const [error, setError] = useState<unknown>(null);
  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const me = await api.post<Me>("/api/v1/auth/login", values);
      await replaceSession(qc, me);
      const next = params.get("next");
      navigate(next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : homePath(me), { replace: true });
    } catch (e) {
      setError(e);
    }
  });
  return (
    <AuthCard title={t("auth.login_title")}>
      {params.get("expired") && <div className="mb-3"><Alert tone="warn">{t("auth.session_expired")}</Alert></div>}
      <form onSubmit={onSubmit} className="flex flex-col gap-3" noValidate>
        <Field label={t("auth.email")} htmlFor="email" error={form.formState.errors.email?.message}>
          <Input id="email" type="email" autoComplete="email" invalid={!!form.formState.errors.email} {...form.register("email")} />
        </Field>
        <Field label={t("auth.password")} htmlFor="password" error={form.formState.errors.password?.message}>
          <Input id="password" type="password" autoComplete="current-password" invalid={!!form.formState.errors.password} {...form.register("password")} />
        </Field>
        <ErrorText error={error} />
        <Button type="submit" loading={form.formState.isSubmitting} block>{t("auth.login")}</Button>
        <div className="flex justify-between text-sm">
          <Link className="text-petrol underline" to="/forgot-password">{t("auth.forgot")}</Link>
          <Link className="text-petrol underline" to="/register">{t("auth.no_account")}</Link>
        </div>
      </form>
    </AuthCard>
  );
}

export function RegisterPage() {
  const { t, i18n } = useTranslation();
  const { me } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [kind, setKind] = useState<"RETAILER" | "WHOLESALER" | null>((params.get("profile") as "RETAILER" | "WHOLESALER") || null);
  useEffect(() => {
    // Resume an incomplete file instead of creating a second account.
    if (me?.authenticated && me.active_organization) navigate(homePath(me), { replace: true });
  }, [me, navigate]);
  const schema = z.object({
    first_name: z.string().min(1, t("validation.required")),
    last_name: z.string().min(1, t("validation.required")),
    email: z.string().email(t("validation.email")),
    password: z.string().min(10, t("validation.password_min")),
  });
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const [error, setError] = useState<unknown>(null);
  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const me2 = await api.post<Me>("/api/v1/auth/register", { ...values, kind, language: i18n.language });
      await replaceSession(qc, me2);
      navigate("/onboarding", { replace: true });
    } catch (e) {
      if (!applyServerErrors(e, form.setError, (c) => t(`codes.${c}`, { defaultValue: c }))) setError(e);
    }
  });
  if (!kind) {
    return (
      <AuthCard title={t("register.choose_profile")}>
        <p className="mb-3 text-sm text-navy-500">{t("register.step", { n: 1, total: 3 })}</p>
        <div className="flex flex-col gap-3">
          <Button variant="secondary" className="justify-start py-3 text-start" onClick={() => setKind("RETAILER")}>{t("public.cta_retailer")} — {t("register.retailer_hint")}</Button>
          <Button variant="secondary" className="justify-start py-3 text-start" onClick={() => setKind("WHOLESALER")}>{t("public.cta_wholesaler")} — {t("register.wholesaler_hint")}</Button>
        </div>
      </AuthCard>
    );
  }
  return (
    <AuthCard title={kind === "RETAILER" ? t("register.title_retailer") : t("register.title_wholesaler")}>
      <p className="mb-3 text-sm text-navy-500">{t("register.step", { n: 2, total: 3 })} · <button type="button" className="text-petrol underline" onClick={() => setKind(null)}>{t("register.change_profile")}</button></p>
      <form onSubmit={onSubmit} className="flex flex-col gap-3" noValidate>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("register.first_name")} htmlFor="first_name" error={form.formState.errors.first_name?.message}>
            <Input id="first_name" autoComplete="given-name" invalid={!!form.formState.errors.first_name} {...form.register("first_name")} />
          </Field>
          <Field label={t("register.last_name")} htmlFor="last_name" error={form.formState.errors.last_name?.message}>
            <Input id="last_name" autoComplete="family-name" invalid={!!form.formState.errors.last_name} {...form.register("last_name")} />
          </Field>
        </div>
        <Field label={t("auth.email")} htmlFor="email" error={form.formState.errors.email?.message}>
          <Input id="email" type="email" autoComplete="email" invalid={!!form.formState.errors.email} {...form.register("email")} />
        </Field>
        <Field label={t("auth.password")} htmlFor="password" hint={t("validation.password_min")} error={form.formState.errors.password?.message}>
          <Input id="password" type="password" autoComplete="new-password" invalid={!!form.formState.errors.password} {...form.register("password")} />
        </Field>
        <ErrorText error={error} />
        <Button type="submit" loading={form.formState.isSubmitting} block>{t("register.create")}</Button>
      </form>
    </AuthCard>
  );
}

export function VerifyEmailPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const q = useQuery({ queryKey: ["verify", token], queryFn: () => api.post("/api/v1/auth/verify-email", { token }), retry: false, enabled: !!token });
  const { refresh } = useSession();
  useEffect(() => { if (q.isSuccess) void refresh(); }, [q.isSuccess, refresh]);
  return (
    <AuthCard title={t("verify.title")}>
      {q.isLoading && <Spinner label={t("common.loading")} />}
      {q.isSuccess && <Alert tone="ok" title={t("verify.ok")} action={<Link className="font-semibold underline" to="/onboarding">{t("verify.continue")}</Link>} />}
      {(q.isError || !token) && <Alert tone="danger" title={t("verify.invalid")}>{t("verify.invalid_help")}</Alert>}
    </AuthCard>
  );
}

export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const [sent, setSent] = useState(false);
  const form = useForm<{ email: string }>();
  const [error, setError] = useState<unknown>(null);
  const onSubmit = form.handleSubmit(async ({ email }) => {
    setError(null);
    try {
      await api.post("/api/v1/auth/password-reset", { email });
      setSent(true);
    } catch (e) {
      setError(e);
    }
  });
  return (
    <AuthCard title={t("reset.forgot_title")}>
      {sent ? <Alert tone="ok">{t("reset.sent_neutral")}</Alert> : (
        <form onSubmit={onSubmit} className="flex flex-col gap-3">
          <Field label={t("auth.email")} htmlFor="email"><Input id="email" type="email" required {...form.register("email", { required: true })} /></Field>
          <ErrorText error={error} />
          <Button type="submit" loading={form.formState.isSubmitting}>{t("reset.send")}</Button>
        </form>
      )}
    </AuthCard>
  );
}

export function ResetPasswordPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const [done, setDone] = useState(false);
  const form = useForm<{ password: string }>();
  const [error, setError] = useState<unknown>(null);
  const onSubmit = form.handleSubmit(async ({ password }) => {
    setError(null);
    try {
      await api.post("/api/v1/auth/password-reset/confirm", { token: params.get("token"), password });
      setDone(true);
    } catch (e) {
      setError(e);
    }
  });
  return (
    <AuthCard title={t("reset.title")}>
      {done ? <Alert tone="ok" action={<Link className="font-semibold underline" to="/login">{t("auth.login")}</Link>}>{t("reset.done")}</Alert> : (
        <form onSubmit={onSubmit} className="flex flex-col gap-3">
          <Field label={t("reset.new_password")} htmlFor="password" hint={t("validation.password_min")}><Input id="password" type="password" autoComplete="new-password" {...form.register("password", { required: true })} /></Field>
          <ErrorText error={error} />
          <Button type="submit" loading={form.formState.isSubmitting}>{t("reset.save")}</Button>
        </form>
      )}
    </AuthCard>
  );
}

export function InvitationPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { me } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const info = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => api.get<{ email: string; role: string; organization_name: string; account_exists: boolean; expires_at: string }>("/api/v1/invitations/lookup", {}, { token }),
    retry: false,
  });
  const form = useForm<{ first_name: string; last_name: string; password: string }>();
  const [error, setError] = useState<unknown>(null);
  const accept = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const me2 = await api.post<Me>("/api/v1/invitations/accept", { token, ...values });
      await replaceSession(qc, me2);
      navigate(homePath(me2), { replace: true });
    } catch (e) {
      setError(e);
    }
  });
  return (
    <AuthCard title={t("invite.title")}>
      {info.isLoading && <Spinner />}
      {info.isError && <Alert tone="danger" title={t("invite.invalid")}>{(info.error as ApiError).message}</Alert>}
      {info.data && (
        <form onSubmit={accept} className="flex flex-col gap-3">
          <p className="text-sm text-navy-700">{t("invite.intro", { org: info.data.organization_name, role: t(`roles.${info.data.role}`) })}</p>
          <p className="text-sm"><bdi>{info.data.email}</bdi></p>
          {info.data.account_exists && !me?.authenticated && (
            <Alert tone="info" action={<Link className="font-semibold underline" to={`/login?next=${encodeURIComponent(`/invitation?token=${token}`)}`}>{t("auth.login")}</Link>}>{t("invite.login_first")}</Alert>
          )}
          {!info.data.account_exists && !me?.authenticated && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <Field label={t("register.first_name")} htmlFor="fn"><Input id="fn" {...form.register("first_name")} /></Field>
                <Field label={t("register.last_name")} htmlFor="ln"><Input id="ln" {...form.register("last_name")} /></Field>
              </div>
              <Field label={t("auth.password")} htmlFor="pw" hint={t("validation.password_min")}><Input id="pw" type="password" autoComplete="new-password" {...form.register("password")} /></Field>
            </>
          )}
          <ErrorText error={error} />
          {(me?.authenticated || !info.data.account_exists) && <Button type="submit" loading={form.formState.isSubmitting}>{t("invite.accept")}</Button>}
        </form>
      )}
    </AuthCard>
  );
}
