import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError } from "@/api/client";

/** Map server field errors (details.fields) onto react-hook-form fields; returns true if any were mapped. */
export function applyServerErrors<T extends FieldValues>(err: unknown, setError: UseFormSetError<T>, translate: (code: string) => string): boolean {
  if (!(err instanceof ApiError)) return false;
  const fields = err.fieldErrors;
  let mapped = false;
  for (const [k, codes] of Object.entries(fields)) {
    setError(k as Path<T>, { type: "server", message: codes.map(translate).join(" ") });
    mapped = true;
  }
  return mapped;
}
