import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import ar from "./ar.json";
import fr from "./fr.json";

const stored = typeof localStorage !== "undefined" ? localStorage.getItem("stocklink.lang") : null;

export function applyDirection(lang: string) {
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
}

i18n.use(initReactI18next).init({
  resources: { fr: { translation: fr }, ar: { translation: ar } },
  lng: stored === "ar" ? "ar" : "fr",
  fallbackLng: "fr",
  interpolation: { escapeValue: false },
  returnNull: false,
});
applyDirection(i18n.language);
i18n.on("languageChanged", (lng) => {
  applyDirection(lng);
  localStorage.setItem("stocklink.lang", lng);
});

export default i18n;
