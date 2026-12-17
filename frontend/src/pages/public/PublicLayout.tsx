import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet } from "react-router-dom";

import { LanguageToggle, Logo } from "@/layouts/AppShell";
import { homePath, useSession } from "@/lib/session";

export function PublicLayout() {
  const { t } = useTranslation();
  const { me } = useSession();
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:p-2">{t("common.skip_to_content")}</a>
      <header className="border-b border-navy-100 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-2">
          <Link to="/" aria-label={t("nav.home")}><Logo /></Link>
          <nav aria-label={t("nav.public")} className="flex flex-wrap items-center gap-1 text-sm font-semibold">
            <NavLink className="min-h-touch inline-flex items-center rounded-lg px-3 text-navy hover:bg-navy-100" to="/how-it-works">{t("public.nav_how")}</NavLink>
            <NavLink className="min-h-touch inline-flex items-center rounded-lg px-3 text-navy hover:bg-navy-100" to="/pricing">{t("public.nav_pricing")}</NavLink>
            <NavLink className="min-h-touch inline-flex items-center rounded-lg px-3 text-navy hover:bg-navy-100" to="/help">{t("public.nav_help")}</NavLink>
            <LanguageToggle />
            {me?.authenticated ? (
              <Link className="min-h-touch inline-flex items-center rounded-lg bg-petrol px-4 text-white" to={homePath(me)}>{t("public.open_app")}</Link>
            ) : (
              <>
                <Link className="min-h-touch inline-flex items-center rounded-lg px-3 text-petrol" to="/login">{t("auth.login")}</Link>
                <Link className="min-h-touch inline-flex items-center rounded-lg bg-petrol px-4 text-white" to="/register">{t("auth.register")}</Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main id="main" className="flex-1"><Outlet /></main>
      <footer className="border-t border-navy-100 bg-white py-6 text-center text-xs text-navy-500">
        <p>{t("public.footer")}</p>
      </footer>
    </div>
  );
}
