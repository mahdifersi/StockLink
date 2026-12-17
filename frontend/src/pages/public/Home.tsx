import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import type { Plan } from "@/api/types";
import { Card, Money } from "@/components/ui";

const STEPS = ["search", "compare", "minimum", "checkout", "track"] as const;

export function Home() {
  const { t } = useTranslation();
  return (
    <div>
      <section className="bg-navy text-white">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 py-12 md:grid-cols-2 md:py-16">
          <div className="flex flex-col gap-4">
            <h1 className="text-3xl font-bold leading-tight md:text-4xl">{t("public.hero_title")}</h1>
            <p className="text-navy-100">{t("public.hero_subtitle")}</p>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Link to="/register?profile=RETAILER" className="min-h-touch inline-flex items-center justify-center rounded-lg bg-petrol px-5 font-semibold text-white hover:bg-petrol-600">{t("public.cta_retailer")}</Link>
              <Link to="/register?profile=WHOLESALER" className="min-h-touch inline-flex items-center justify-center rounded-lg border border-white/40 px-5 font-semibold text-white hover:bg-white/10">{t("public.cta_wholesaler")}</Link>
            </div>
          </div>
          <Card className="text-navy" as="div">
            <p className="mb-3 text-sm font-semibold uppercase tracking-wide text-navy-500">{t("public.demo_title")}</p>
            <ol className="flex flex-col gap-3">
              {STEPS.map((s, i) => (
                <li key={s} className="flex gap-3">
                  <span aria-hidden className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-petrol-100 text-sm font-bold text-petrol-700">{i + 1}</span>
                  <span className="text-sm">{t(`public.step_${s}`)}</span>
                </li>
              ))}
            </ol>
          </Card>
        </div>
      </section>
      <section className="mx-auto grid max-w-6xl gap-4 px-4 py-10 md:grid-cols-2">
        <Card>
          <h2 className="mb-2 text-lg font-bold text-navy">{t("public.for_retailers")}</h2>
          <ul className="list-disc space-y-1 ps-5 text-sm text-navy-700">
            {["r1", "r2", "r3", "r4"].map((k) => <li key={k}>{t(`public.retailer_${k}`)}</li>)}
          </ul>
        </Card>
        <Card>
          <h2 className="mb-2 text-lg font-bold text-navy">{t("public.for_wholesalers")}</h2>
          <ul className="list-disc space-y-1 ps-5 text-sm text-navy-700">
            {["w1", "w2", "w3", "w4"].map((k) => <li key={k}>{t(`public.wholesaler_${k}`)}</li>)}
          </ul>
        </Card>
      </section>
      <PricingSection />
      <Faq />
    </div>
  );
}

export function PricingSection() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["plans"], queryFn: () => api.get<Plan[]>("/api/v1/plans") });
  return (
    <section className="mx-auto max-w-6xl px-4 py-10" aria-labelledby="pricing-title">
      <h2 id="pricing-title" className="mb-1 text-2xl font-bold text-navy">{t("public.pricing_title")}</h2>
      <p className="mb-4 text-sm text-navy-500">{t("public.pricing_subtitle")}</p>
      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <h3 className="font-bold text-navy">{t("public.plan_retailer")}</h3>
          <p className="my-2 text-2xl font-bold text-petrol"><Money value={0} /></p>
          <p className="text-sm text-navy-700">{t("public.plan_retailer_desc")}</p>
        </Card>
        {(q.data ?? []).map((p) => (
          <Card key={p.id}>
            <h3 className="font-bold text-navy">{p.name}</h3>
            <p className="my-2 text-2xl font-bold text-petrol"><Money value={p.monthly_price_millimes} /> <span className="text-sm font-normal text-navy-500">{p.is_trial ? t("public.per_trial", { days: p.duration_days }) : t("public.per_month")}</span></p>
            <ul className="space-y-1 text-sm text-navy-700">
              <li>{t("public.plan_offers", { n: p.max_published_offers })}</li>
              <li>{t("public.plan_members", { n: p.max_active_members })}</li>
            </ul>
          </Card>
        ))}
      </div>
      <p className="mt-3 text-xs text-navy-500">{t("public.pricing_note")}</p>
    </section>
  );
}

export function Faq() {
  const { t } = useTranslation();
  return (
    <section className="mx-auto max-w-3xl px-4 py-10" aria-labelledby="faq-title">
      <h2 id="faq-title" className="mb-4 text-2xl font-bold text-navy">{t("public.faq_title")}</h2>
      {["q1", "q2", "q3", "q4", "q5", "q6"].map((k) => (
        <details key={k} className="mb-2 rounded-lg border border-navy-100 bg-white p-3">
          <summary className="min-h-touch cursor-pointer font-semibold text-navy">{t(`public.faq_${k}`)}</summary>
          <p className="mt-2 text-sm text-navy-700">{t(`public.faq_${k}_a`)}</p>
        </details>
      ))}
    </section>
  );
}

export function HowItWorks() {
  const { t } = useTranslation();
  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <h1 className="mb-4 text-2xl font-bold text-navy">{t("public.how_title")}</h1>
      <ol className="flex flex-col gap-3">
        {STEPS.map((s, i) => (
          <li key={s}><Card><p className="font-semibold text-navy">{i + 1}. {t(`public.step_${s}`)}</p><p className="mt-1 text-sm text-navy-700">{t(`public.step_${s}_detail`)}</p></Card></li>
        ))}
      </ol>
      <p className="mt-4 text-sm text-navy-500">{t("public.how_payment")}</p>
    </div>
  );
}

export function PricingPage() {
  return <PricingSection />;
}

export function HelpPage() {
  return <Faq />;
}
