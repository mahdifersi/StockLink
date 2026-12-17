import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { api, setActiveOrganizationId } from "@/api/client";
import type { ActiveOrg, Me } from "@/api/types";

interface SessionValue {
  me: Me | undefined;
  loading: boolean;
  org: ActiveOrg | null;
  can: (perm: string) => boolean;
  refresh: () => Promise<unknown>;
  switchOrganization: (id: string) => Promise<void>;
  logout: () => Promise<void>;
}

const Ctx = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { i18n } = useTranslation();
  const q = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/v1/me"), staleTime: 30_000 });
  const org = q.data?.active_organization ?? null;
  setActiveOrganizationId(org?.id ?? null);

  useEffect(() => {
    const lang = q.data?.user?.preferred_language;
    if (lang && !localStorage.getItem("stocklink.lang") && lang !== i18n.language) void i18n.changeLanguage(lang);
  }, [q.data?.user?.preferred_language, i18n]);

  useEffect(() => {
    const onUnauthorized = () => void qc.invalidateQueries({ queryKey: ["me"] });
    window.addEventListener("stocklink:unauthorized", onUnauthorized);
    return () => window.removeEventListener("stocklink:unauthorized", onUnauthorized);
  }, [qc]);

  const switchOrganization = useCallback(
    async (id: string) => {
      const me = await api.post<Me>("/api/v1/me/active-organization", { organization_id: id });
      // Private caches belong to the previous organization: drop them, then publish the new context.
      sessionStorage.removeItem("stocklink.checkout");
      await replaceSession(qc, me);
    },
    [qc],
  );

  const logout = useCallback(async () => {
    await api.post("/api/v1/auth/logout");
    sessionStorage.clear();
    await replaceSession(qc, await api.get<Me>("/api/v1/me"));
  }, [qc]);

  const value: SessionValue = {
    me: q.data,
    loading: q.isLoading,
    org,
    can: (perm) => !!org?.permissions.includes(perm),
    refresh: () => qc.invalidateQueries({ queryKey: ["me"] }),
    switchOrganization,
    logout,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside provider");
  return v;
}

/**
 * New identity or active organization: drop every private cache, then publish the new context.
 * Never qc.clear() here: it removes the ["me"] query without notifying its observers, so mounted
 * components (SessionProvider, guards) would keep the previous identity until a full reload.
 */
export async function replaceSession(qc: QueryClient, me: Me) {
  await qc.cancelQueries(); // an in-flight /me (previous identity) must not land after the new value
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
  qc.setQueryData(["me"], me);
  setActiveOrganizationId(me.active_organization?.id ?? null);
}

/** Home route for the current context. */
export function homePath(me: Me | undefined): string {
  if (!me?.authenticated) return "/";
  const org = me.active_organization;
  if (!org) return me.user?.is_platform_admin ? "/platform" : "/onboarding";
  if (org.status !== "APPROVED" && org.status !== "SUSPENDED") return "/onboarding";
  return org.kind === "WHOLESALER" ? "/sell" : "/buy";
}
