import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import type { Me } from "@/api/types";
import { Button, Dialog } from "@/components/ui";
import { useSession } from "@/lib/session";

export type TourKey = "RETAILER" | "WHOLESALER" | "PLATFORM";

/** A step explains one service; `path` opens the page it talks about, `perm` hides it from roles without the right. */
export interface TourStep { id: string; icon: string; path?: string; perm?: string }

export const TOURS: Record<TourKey, TourStep[]> = {
  RETAILER: [
    { id: "welcome", icon: "👋", path: "/buy" },
    { id: "home", icon: "🏠", path: "/buy" },
    { id: "catalog", icon: "🔎", path: "/buy/catalog" },
    { id: "offer", icon: "📦", path: "/buy/catalog" },
    { id: "compare", icon: "⚖️", path: "/buy/catalog" },
    { id: "cart", icon: "🛒", path: "/buy/cart", perm: "buy.order" },
    { id: "checkout", icon: "✅", path: "/buy/cart", perm: "buy.order" },
    { id: "orders", icon: "🚚", path: "/buy/orders" },
    { id: "incidents", icon: "⚠️", path: "/buy/orders", perm: "buy.incident" },
    { id: "account", icon: "👤", path: "/buy/account" },
    { id: "end", icon: "🎉" },
  ],
  WHOLESALER: [
    { id: "welcome", icon: "👋", path: "/sell" },
    { id: "home", icon: "🏠", path: "/sell" },
    { id: "offers", icon: "🏷️", path: "/sell/offers", perm: "catalog.view" },
    { id: "pricing", icon: "💰", path: "/sell/offers", perm: "prices.edit" },
    { id: "import", icon: "📥", path: "/sell/offers/import", perm: "imports" },
    { id: "stock", icon: "📊", path: "/sell/stock", perm: "stock.view" },
    { id: "orders", icon: "📦", path: "/sell/orders", perm: "orders.view" },
    { id: "payments", icon: "💵", path: "/sell/orders", perm: "payments.record" },
    { id: "promos", icon: "🎟️", path: "/sell/promos", perm: "prices.edit" },
    { id: "delivery", icon: "🚚", path: "/sell/settings/delivery", perm: "shop.manage" },
    { id: "plan", icon: "💳", path: "/sell/plan", perm: "subscription.manage" },
    { id: "team", icon: "👥", path: "/sell/account", perm: "team.manage" },
    { id: "end", icon: "🎉" },
  ],
  PLATFORM: [
    { id: "welcome", icon: "👋", path: "/platform" },
    { id: "reviews", icon: "✅", path: "/platform/reviews" },
    { id: "products", icon: "🏷️", path: "/platform/products" },
    { id: "incidents", icon: "⚠️", path: "/platform/incidents" },
    { id: "plans", icon: "💳", path: "/platform/plans" },
    { id: "oversight", icon: "🛰️", path: "/platform/more" },
    { id: "end", icon: "🎉" },
  ],
};

/** Steps the current user may see (permission-based); admins see every platform step. */
export function stepsFor(key: TourKey, can: (perm: string) => boolean): TourStep[] {
  return TOURS[key].filter((s) => !s.perm || can(s.perm));
}

const REPLAY_EVENT = "stocklink:tour";

/** Reopens the guided tour from anywhere (header "Guide" button, account page…). */
export function replayTour() {
  window.dispatchEvent(new CustomEvent(REPLAY_EVENT));
}

/**
 * Guided tour shown automatically at the first visit of each space (retailer, wholesaler, platform),
 * remembered on the server per user and profile, and replayable at any time.
 */
export function ProductTour({ tourKey }: { tourKey: TourKey }) {
  const { t } = useTranslation();
  const { me, can } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const steps = useMemo(() => stepsFor(tourKey, can), [tourKey, can]);
  const seen = me?.user?.tutorials_seen?.includes(tourKey) ?? true;
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const autoShown = useRef(false);

  // First visit of this space: open once the session is known.
  useEffect(() => {
    if (!seen && !autoShown.current && me?.authenticated) {
      autoShown.current = true;
      setIndex(0);
      setOpen(true);
    }
  }, [seen, me?.authenticated]);

  useEffect(() => {
    const onReplay = () => { setIndex(0); setOpen(true); };
    window.addEventListener(REPLAY_EVENT, onReplay);
    return () => window.removeEventListener(REPLAY_EVENT, onReplay);
  }, []);

  const step = steps[Math.min(index, steps.length - 1)];

  // Each step shows the page it explains.
  useEffect(() => {
    if (open && step?.path && location.pathname !== step.path) navigate(step.path);
  }, [open, step?.path, location.pathname, navigate]);

  const close = (outcome: "completed" | "skipped") => {
    setOpen(false);
    // Remembered on the server (all devices); updating "me" in place keeps every component in sync.
    void api.post<Me>("/api/v1/me/tutorial", { key: tourKey, outcome })
      .then((next) => qc.setQueryData(["me"], next))
      .catch(() => undefined);
  };

  if (!open || !step) return null;
  const n = index + 1;
  const last = n === steps.length;
  const base = `tour.${tourKey}.${step.id}`;
  const points = t(`${base}.points`, { returnObjects: true }) as unknown;
  return (
    <Dialog
      open
      title={t(`${base}.title`)}
      onClose={() => close("skipped")}
      footer={
        <>
          {!last && <Button variant="ghost" onClick={() => close("skipped")}>{t("tour.skip")}</Button>}
          <span className="flex-1" />
          {index > 0 && <Button variant="secondary" onClick={() => setIndex((i) => i - 1)}>{t("tour.previous")}</Button>}
          {last
            ? <Button onClick={() => close("completed")}>{t("tour.finish")}</Button>
            : <Button onClick={() => setIndex((i) => i + 1)}>{index === 0 ? t("tour.start") : t("tour.next")}</Button>}
        </>
      }
    >
      <div className="flex flex-col gap-3" aria-live="polite">
        <p className="text-xs font-semibold uppercase tracking-wide text-navy-500">{t("tour.label")} · {t("tour.step", { n, total: steps.length })}</p>
        <div className="h-1.5 w-full overflow-hidden rounded bg-navy-100" role="progressbar" aria-label={t("tour.progress")} aria-valuemin={1} aria-valuemax={steps.length} aria-valuenow={n}>
          <div className="h-full bg-petrol transition-all" style={{ width: `${(n / steps.length) * 100}%` }} />
        </div>
        <p className="flex items-start gap-3 text-sm">
          <span aria-hidden className="text-3xl leading-none">{step.icon}</span>
          <span>{t(`${base}.body`)}</span>
        </p>
        {Array.isArray(points) && points.length > 0 && (
          <ul className="flex list-disc flex-col gap-1.5 ps-5 text-sm">
            {(points as string[]).map((p) => <li key={p}>{p}</li>)}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
