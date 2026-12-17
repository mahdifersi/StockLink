import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { api } from "@/api/client";
import type { Me } from "@/api/types";
import { Alert, Button, Card, ErrorText, Field, Input, PageHeader } from "@/components/ui";
import { replaceSession, useSession } from "@/lib/session";

interface OtpSetup { secret: string; otpauth_uri: string }

/** Second factor for platform administrators: enrolment (first time) then a code at each login. */
export function AdminOtpPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { me, logout } = useSession();
  const enrolled = !!me?.user?.otp?.enrolled;
  const [code, setCode] = useState("");
  const setup = useMutation({ mutationFn: () => api.post<OtpSetup>("/api/v1/auth/otp/setup") });
  const verify = useMutation({
    mutationFn: () => api.post<Me>("/api/v1/auth/otp/verify", { code: code.replace(/\s/g, "") }),
    onSuccess: (next) => replaceSession(qc, next),
    onError: () => setCode(""),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (/^\d{6}$/.test(code.replace(/\s/g, ""))) verify.mutate();
  };
  const grouped = setup.data?.secret.replace(/(.{4})/g, "$1 ").trim();

  return (
    <div className="mx-auto flex max-w-md flex-col gap-4">
      <PageHeader title={t("otp.title")} subtitle={enrolled ? t("otp.enter_help") : t("otp.enrol_help")} />
      {!enrolled && (
        <Card>
          <h2 className="mb-2 font-bold text-navy">{t("otp.step1")}</h2>
          {!setup.data ? (
            <Button onClick={() => setup.mutate()} loading={setup.isPending}>{t("otp.show_secret")}</Button>
          ) : (
            <div className="flex flex-col gap-2">
              <p className="text-sm">{t("otp.secret_label")}</p>
              <code dir="ltr" className="select-all rounded-lg bg-navy-100 p-3 text-center font-mono text-lg tracking-wider">{grouped}</code>
              <a className="text-sm font-semibold text-petrol underline" href={setup.data.otpauth_uri}>{t("otp.open_app")}</a>
              <Alert tone="warn">{t("otp.secret_warning")}</Alert>
            </div>
          )}
          <ErrorText error={setup.error} />
        </Card>
      )}
      {(enrolled || setup.data) && (
        <Card>
          <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
            {!enrolled && <h2 className="font-bold text-navy">{t("otp.step2")}</h2>}
            <Field label={t("otp.code")} htmlFor="otp-code" hint={t("otp.code_hint")}>
              <Input id="otp-code" inputMode="numeric" autoComplete="one-time-code" dir="ltr" maxLength={7} autoFocus
                value={code} onChange={(e) => setCode(e.target.value.replace(/[^\d ]/g, ""))} invalid={!!verify.error} />
            </Field>
            <ErrorText error={verify.error} />
            <Button type="submit" loading={verify.isPending} disabled={!/^\d{6}$/.test(code.replace(/\s/g, ""))}>{t("otp.verify")}</Button>
          </form>
        </Card>
      )}
      <p className="text-sm text-navy-500">{t("otp.lost")}</p>
      <Button variant="ghost" onClick={() => void logout()}>{t("nav.logout")}</Button>
    </div>
  );
}
