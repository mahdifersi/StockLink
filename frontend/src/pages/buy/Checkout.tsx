import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { api, ApiError, newKey } from "@/api/client";
import type { ConfirmResult, Quote } from "@/api/types";
import { Alert, Button, Card, Money, PageHeader, Spinner } from "@/components/ui";
import { formatDateTime } from "@/lib/format";

interface Stored { quote: Quote; key: string; unknown?: boolean }
const KEY = "stocklink.checkout";

function load(): Stored | null {
  try { return JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { return null; }
}
function save(s: Stored | null) {
  if (s) sessionStorage.setItem(KEY, JSON.stringify(s)); else sessionStorage.removeItem(KEY);
}

export function CheckoutPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [state, setState] = useState<Stored | null>(load);
  const [phase, setPhase] = useState<"idle" | "sending" | "checking">("idle");
  const [error, setError] = useState<ApiError | null>(null);
  const inFlight = useRef(false);

  const finish = useCallback((result: ConfirmResult) => {
    save(null);
    sessionStorage.setItem("stocklink.checkout.result", JSON.stringify(result));
    void qc.invalidateQueries({ queryKey: ["cart"] });
    void qc.invalidateQueries({ queryKey: ["orders"] });
    navigate("/buy/checkout/success", { replace: true });
  }, [navigate, qc]);

  /** Before any new attempt after an unknown outcome, ask the server what happened to this key. */
  const verify = useCallback(async (s: Stored) => {
    setPhase("checking");
    setError(null);
    try {
      const result = await api.get<ConfirmResult>("/api/v1/checkout/confirmations/{key}", { key: s.key });
      finish(result);
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 404) { const next = { ...s, unknown: false }; save(next); setState(next); }
      else if (err.status === 401) navigate("/login?expired=1&next=/buy/checkout");
      else setError(err);
    } finally {
      setPhase("idle");
    }
  }, [finish, navigate]);

  useEffect(() => {
    if (state?.unknown) void verify(state);
    // run once on mount (e.g. after re-login)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!state) return <Navigate to="/buy/cart" replace />;
  const { quote } = state;
  const expired = new Date(quote.expires_at).getTime() <= Date.now();

  const confirm = async () => {
    if (inFlight.current) return; // double-click protection
    inFlight.current = true;
    setPhase("sending");
    setError(null);
    const marked = { ...state, unknown: true };
    save(marked); // if the page dies now, the next visit verifies before retrying
    try {
      const result = await api.post<ConfirmResult>("/api/v1/checkout/confirm", { quote_id: quote.quote_id, cart_version: quote.cart_version }, {}, { idempotencyKey: state.key });
      finish(result);
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 0 || err.status >= 500) { setState(marked); setError(err); }
      else if (err.status === 401) navigate("/login?expired=1&next=/buy/checkout");
      else { const next = { ...state, unknown: false }; save(next); setState(next); setError(err); }
    } finally {
      inFlight.current = false;
      setPhase("idle");
    }
  };

  const refreshQuote = async () => {
    setError(null);
    setPhase("sending");
    try {
      const groups = quote.groups.map((g) => ({ seller_id: g.seller_id, method: g.method, address_id: g.address?.id ?? null }));
      const fresh = await api.post<Quote>("/api/v1/checkout/quote", { groups });
      const next = { quote: fresh, key: newKey() }; // never reuse a key for a new quote
      save(next);
      setState(next);
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setPhase("idle");
    }
  };

  const changed = error && ["QUOTE_CHANGED", "QUOTE_EXPIRED", "QUOTE_SUPERSEDED", "CART_CHANGED"].includes(error.code);
  return (
    <div className="mx-auto max-w-3xl pb-28">
      <PageHeader title={t("checkout.title")} subtitle={t("checkout.valid_until", { time: formatDateTime(quote.expires_at, i18n.language) })} />
      <div className="mb-3"><Alert tone="info">{t("checkout.disclaimer")}</Alert></div>
      {state.unknown && phase !== "checking" && (
        <div className="mb-3"><Alert tone="warn" title={t("checkout.unknown_title")} action={<Button variant="secondary" onClick={() => verify(state)}>{t("checkout.verify")}</Button>}>{t("checkout.unknown")}</Alert></div>
      )}
      {phase === "checking" && <div className="mb-3"><Spinner label={t("checkout.checking")} /></div>}
      {error && changed && (
        <div className="mb-3">
          <Alert tone="warn" title={t(`codes.${error.code}`)} action={<Button onClick={refreshQuote}>{t("checkout.new_quote")}</Button>}>
            {error.message}
            {error.code === "QUOTE_CHANGED" && (
              <span className="mt-1 block">{t("checkout.old_total")} <Money value={error.details?.previous_total_millimes as number} /> → {t("checkout.new_total")} <Money value={error.details?.new_total_millimes as number} /> ({t("checkout.difference")} <Money value={error.details?.difference_millimes as number} />)</span>
            )}
          </Alert>
        </div>
      )}
      {error && !changed && !state.unknown && (
        <div className="mb-3"><Alert tone="danger" title={t(`codes.${error.code}`, { defaultValue: t("errors.generic_title") })} action={<Link className="font-semibold underline" to="/buy/cart">{t("checkout.back_to_cart")}</Link>}>{error.message}</Alert></div>
      )}
      {error && state.unknown && <div className="mb-3"><Alert tone="danger">{t("errors.network")}</Alert></div>}
      <div className="flex flex-col gap-3">
        {quote.groups.map((g) => (
          <Card key={g.seller_id}>
            <h2 className="font-bold text-navy">{g.seller_name}</h2>
            <p className="text-sm text-navy-500">{g.method === "DELIVERY" ? `${t("cart.delivery")} — ${g.address?.recipient_name}, ${g.address?.line}, ${g.address?.city}` : `${t("cart.pickup")} — ${g.pickup_address}`} · {t("offer.lead_time", { n: g.lead_time_days })}</p>
            <ul className="my-2 divide-y divide-navy-100 text-sm">
              {g.lines.map((l) => (
                <li key={l.offer_id} className="flex justify-between gap-2 py-1">
                  <span>{i18n.language === "ar" && l.name_ar ? l.name_ar : l.name_fr} · {l.qty} × <Money value={l.unit_price_millimes} /></span>
                  <Money value={l.line_total_millimes} />
                </li>
              ))}
            </ul>
            <dl className="grid grid-cols-2 gap-1 text-sm">
              <dt>{t("cart.subtotal")}</dt><dd className="text-end"><Money value={g.subtotal_millimes} /></dd>
              {g.discount_millimes > 0 && <><dt className="text-ok">{t("promo.discount_line", { code: g.promo_code })}</dt><dd className="text-end text-ok">−<Money value={g.discount_millimes} /></dd></>}
              <dt>{t("cart.fee")}</dt><dd className="text-end"><Money value={g.fee_millimes} /></dd>
              <dt className="font-semibold">{t("checkout.order_total")}</dt><dd className="text-end"><Money value={g.total_millimes} strong /></dd>
            </dl>
          </Card>
        ))}
      </div>
      <div className="fixed inset-x-0 bottom-14 z-10 border-t border-navy-100 bg-white p-3 lg:static lg:mt-4 lg:rounded-xl lg:border">
        <p className="mb-2 text-lg">{t("checkout.grand_total", { n: quote.groups.length })} <Money value={quote.total_millimes} strong /></p>
        <p className="mb-2 text-xs text-navy-500">{t("checkout.payment_note")}</p>
        {expired && !changed ? <Button block onClick={refreshQuote}>{t("checkout.new_quote")}</Button> : (
          <Button block onClick={confirm} loading={phase === "sending"} disabled={phase !== "idle" || !!changed || state.unknown}>{t("checkout.confirm", { n: quote.groups.length })}</Button>
        )}
      </div>
    </div>
  );
}

export function CheckoutSuccessPage() {
  const { t } = useTranslation();
  const result: ConfirmResult | null = JSON.parse(sessionStorage.getItem("stocklink.checkout.result") ?? "null");
  if (!result) return <Navigate to="/buy/orders" replace />;
  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <h1 className="mb-2 text-xl font-bold text-ok">✓ {t("checkout.success", { n: result.orders.length })}</h1>
        <p className="mb-3 text-sm text-navy-500">{t("checkout.success_help")}</p>
        <ul className="flex flex-col gap-2">
          {result.orders.map((o) => (
            <li key={o.id} className="flex items-center justify-between gap-2 rounded-lg border border-navy-100 p-2">
              <span><bdi className="font-semibold">{o.reference}</bdi> — {o.seller_name}</span>
              <span className="flex items-center gap-2"><Money value={o.total_millimes} /><Link className="font-semibold text-petrol underline" to={`/buy/orders/${o.id}`}>{t("checkout.track")}</Link></span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-sm">{t("checkout.total_paid_later")} <Money value={result.total_millimes} strong /></p>
      </Card>
    </div>
  );
}
