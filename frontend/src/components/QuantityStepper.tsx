import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { cx } from "./ui";

export function nextValid(q: number, min: number, step: number) {
  if (q <= min) return min;
  return min + Math.ceil((q - min) / step) * step;
}
export function isValidQty(q: number, min: number, step: number) {
  return Number.isInteger(q) && q >= min && (q - min) % step === 0;
}

/** − / + buttons move by the seller step; free typing is validated, never silently corrected. */
export function QuantityStepper({ value, min, step, max, onChange, label, compact }: {
  value: number; min: number; step: number; max?: number | null; onChange: (q: number) => void; label: string; compact?: boolean;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const n = Number(text);
  const valid = text !== "" && isValidQty(n, min, step);
  const commit = () => {
    if (valid && n !== value) onChange(n);
  };
  const dec = () => onChange(Math.max(min, value - step));
  const inc = () => onChange(value < min ? min : value + step);
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className={compact ? "sr-only" : "text-xs font-medium text-navy-500"}>{label}</label>
      <div className="flex items-stretch">
        <button type="button" onClick={dec} disabled={value <= min} aria-label={t("qty.decrease", { step })}
          className="min-h-touch min-w-touch rounded-s-lg border border-navy-100 bg-white text-lg font-bold text-navy disabled:text-navy-300">−</button>
        <input id={id} inputMode="numeric" pattern="[0-9]*" value={text} onChange={(e) => setText(e.target.value.replace(/\D/g, ""))}
          onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()}
          aria-invalid={!valid || undefined} aria-describedby={`${id}-help`}
          className={cx("w-16 border-y border-navy-100 text-center text-sm font-semibold tabular-nums text-navy focus:outline-none focus:ring-2 focus:ring-petrol/30", !valid && "border-danger")} />
        <button type="button" onClick={inc} disabled={max !== undefined && max !== null && value + step > max} aria-label={t("qty.increase", { step })}
          className="min-h-touch min-w-touch rounded-e-lg border border-navy-100 bg-white text-lg font-bold text-navy disabled:text-navy-300">+</button>
      </div>
      <p id={`${id}-help`} className={cx("text-xs", valid ? "text-navy-500" : "font-medium text-danger")}>
        {valid ? t("qty.rule", { min, step }) : t("qty.invalid", { next: nextValid(n || 0, min, step) })}
      </p>
    </div>
  );
}
