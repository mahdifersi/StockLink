import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { Category, Governorate } from "@/api/types";

export function useGovernorates() {
  return useQuery({ queryKey: ["governorates"], queryFn: () => api.get<Governorate[]>("/api/v1/reference/governorates"), staleTime: Infinity });
}
export function useCategories() {
  return useQuery({ queryKey: ["categories"], queryFn: () => api.get<Category[]>("/api/v1/reference/categories"), staleTime: 300_000 });
}
export function govName(list: Governorate[] | undefined, code: string, lang: string) {
  const g = list?.find((x) => x.code === code);
  return g ? (lang === "ar" ? g.name_ar : g.name_fr) : code;
}
