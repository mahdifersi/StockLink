import { forwardRef, useEffect, useId, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/api/client";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
const variants: Record<Variant, string> = {
  primary: "bg-petrol text-white hover:bg-petrol-700 disabled:bg-navy-300",
  secondary: "bg-white text-navy border border-navy-100 hover:border-navy-300 disabled:text-navy-300",
  ghost: "text-petrol hover:bg-petrol-50 disabled:text-navy-300",
  danger: "bg-danger text-white hover:opacity-90 disabled:opacity-50",
};

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; block?: boolean }>(
  function Button({ variant = "primary", loading, block, className, children, disabled, ...rest }, ref) {
    return (
      <button
        ref={ref}
        className={cx("inline-flex min-h-touch items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-petrol disabled:cursor-not-allowed", variants[variant], block && "w-full", className)}
        disabled={disabled || loading}
        aria-busy={loading || undefined}
        {...rest}
      >
        {loading && <Spinner small />}
        {children}
      </button>
    );
  },
);

export function Spinner({ small, label }: { small?: boolean; label?: string }) {
  return (
    <span role="status" className="inline-flex items-center gap-2 text-navy-500">
      <span aria-hidden className={cx("animate-spin rounded-full border-2 border-current border-t-transparent", small ? "h-4 w-4" : "h-6 w-6")} />
      {label && <span>{label}</span>}
    </span>
  );
}

export function Field({ label, error, hint, children, htmlFor }: { label: string; error?: string | null; hint?: string; children: ReactNode; htmlFor: string }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={htmlFor} className="text-sm font-medium text-navy">{label}</label>
      {children}
      {hint && !error && <p className="text-xs text-navy-500">{hint}</p>}
      {error && <p id={`${htmlFor}-error`} className="text-xs font-medium text-danger" role="alert">⚠ {error}</p>}
    </div>
  );
}

const inputCls = "min-h-touch w-full rounded-lg border border-navy-100 bg-white px-3 text-sm text-navy placeholder:text-navy-300 focus:border-petrol focus:outline-none focus:ring-2 focus:ring-petrol/30 aria-[invalid=true]:border-danger";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }>(function Input({ invalid, className, ...rest }, ref) {
  return <input ref={ref} aria-invalid={invalid || undefined} aria-describedby={invalid && rest.id ? `${rest.id}-error` : undefined} className={cx(inputCls, className)} {...rest} />;
});

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement> & { invalid?: boolean }>(function Select({ invalid, className, children, ...rest }, ref) {
  return <select ref={ref} aria-invalid={invalid || undefined} className={cx(inputCls, className)} {...rest}>{children}</select>;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }>(function Textarea({ invalid, className, ...rest }, ref) {
  return <textarea ref={ref} aria-invalid={invalid || undefined} className={cx(inputCls, "min-h-[88px] py-2", className)} {...rest} />;
});

export function Card({ children, className, as: As = "section" }: { children: ReactNode; className?: string; as?: "section" | "div" | "article" }) {
  return <As className={cx("rounded-xl border border-navy-100 bg-white p-4", className)}>{children}</As>;
}

type Tone = "neutral" | "ok" | "warn" | "danger" | "info";
const tones: Record<Tone, string> = {
  neutral: "bg-navy-100 text-navy-700",
  ok: "bg-ok-50 text-ok",
  warn: "bg-warn-50 text-warn",
  danger: "bg-danger-50 text-danger",
  info: "bg-petrol-50 text-petrol-700",
};
const toneIcon: Record<Tone, string> = { neutral: "•", ok: "✓", warn: "!", danger: "✕", info: "i" };

/** Status badge: always icon + text, never color alone. */
export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", tones[tone])}>
      <span aria-hidden>{toneIcon[tone]}</span>
      {children}
    </span>
  );
}

export function Alert({ tone = "info", title, children, action }: { tone?: Tone; title?: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cx("flex flex-col gap-2 rounded-lg border p-3 text-sm sm:flex-row sm:items-center sm:justify-between", tones[tone], "border-current/20")}>
      <div>
        {title && <p className="font-semibold"><span aria-hidden>{toneIcon[tone]} </span>{title}</p>}
        {children && <div className={title ? "mt-0.5" : ""}>{children}</div>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-bold text-navy sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-navy-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-navy-100 bg-white px-4 py-10 text-center">
      <p className="font-semibold text-navy">{title}</p>
      {children && <div className="max-w-md text-sm text-navy-500">{children}</div>}
      {action}
    </div>
  );
}

/** Uniform rendering of loading / error / forbidden states for a query. */
export function QueryState({ query, children, empty }: { query: { isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown }; children: ReactNode; empty?: ReactNode }) {
  const { t } = useTranslation();
  if (query.isLoading) return <div className="py-10 text-center"><Spinner label={t("common.loading")} /></div>;
  if (query.isError) {
    const err = query.error as ApiError;
    if (err?.status === 403) return <Alert tone="danger" title={t("errors.forbidden_title")}>{err.message || t("errors.forbidden")}</Alert>;
    if (err?.status === 404) return <Alert tone="warn" title={t("errors.not_found_title")}>{t("errors.not_found")}</Alert>;
    return (
      <Alert tone="danger" title={err?.status === 0 ? t("errors.network_title") : t("errors.generic_title")}
        action={<Button variant="secondary" onClick={() => query.refetch()}>{t("common.retry")}</Button>}>
        {err?.status === 0 ? t("errors.network") : err?.message || t("errors.generic")}
      </Alert>
    );
  }
  return <>{empty ?? children}</>;
}

export function ErrorText({ error }: { error: unknown }) {
  const { t } = useTranslation();
  if (!error) return null;
  const e = error as ApiError;
  // Known business codes are translated (FR/AR); otherwise the server message is shown as is.
  const msg = e.status === 0 ? t("errors.network") : t(`codes.${e.code}`, { defaultValue: e.message || t("errors.generic") });
  return <Alert tone="danger">{msg}</Alert>;
}

/** Accessible modal dialog used to confirm consequential actions with a summary. */
export function Dialog({ open, title, onClose, children, footer }: { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal?.();
    if (!open && d.open) d.close?.();
  }, [open]);
  if (!open) return null;
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }} className="w-[min(92vw,560px)] rounded-xl p-0 backdrop:bg-navy/40" open={typeof HTMLDialogElement === "undefined" ? true : undefined}>
      <div className="flex flex-col gap-3 p-4">
        <h2 id={id} className="text-lg font-bold text-navy">{title}</h2>
        <div className="text-sm text-navy-700">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 pt-2">{footer}</div>}
      </div>
    </dialog>
  );
}

export function Money({ value, className, strong }: { value: number | null | undefined; className?: string; strong?: boolean }) {
  const { t } = useTranslation();
  if (value === null || value === undefined) return <span className={className}>—</span>;
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);
  const units = String(Math.floor(abs / 1000)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const frac = String(abs % 1000).padStart(3, "0");
  return (
    <bdi className={cx("tabular-nums whitespace-nowrap", strong && "font-bold", className)}>
      {sign}{units},{frac} {t("common.currency")}
    </bdi>
  );
}

export function Pagination({ page, numPages, onPage }: { page: number; numPages: number; onPage: (p: number) => void }) {
  const { t } = useTranslation();
  if (numPages <= 1) return null;
  return (
    <nav aria-label={t("common.pagination")} className="mt-4 flex items-center justify-center gap-2">
      <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>{t("common.previous")}</Button>
      <span className="text-sm text-navy-500 tabular-nums">{t("common.page_of", { page, total: numPages })}</span>
      <Button variant="secondary" disabled={page >= numPages} onClick={() => onPage(page + 1)}>{t("common.next")}</Button>
    </nav>
  );
}

export function Tabs<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="-mx-1 mb-4 flex gap-1 overflow-x-auto px-1">
      {options.map((o) => (
        <button key={o.value} role="tab" aria-selected={value === o.value} onClick={() => onChange(o.value)}
          className={cx("min-h-touch whitespace-nowrap rounded-lg px-3 text-sm font-semibold", value === o.value ? "bg-navy text-white" : "bg-white text-navy-700 border border-navy-100")}>
          {o.label}{o.count !== undefined && <span className="ms-1 tabular-nums opacity-80">({o.count})</span>}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label, value, help }: { label: string; value: ReactNode; help?: string }) {
  return (
    <Card className="flex flex-col gap-1">
      <p className="flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-navy-500">
        {label}
        {help && <span title={help} aria-label={help} className="cursor-help rounded-full border border-navy-300 px-1 text-[10px] normal-case">?</span>}
      </p>
      <p className="text-lg font-bold text-navy">{value}</p>
      {help && <p className="sr-only">{help}</p>}
    </Card>
  );
}
