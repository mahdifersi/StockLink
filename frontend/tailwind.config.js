/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: { DEFAULT: "#102A43", 700: "#243B53", 500: "#486581", 300: "#9FB3C8", 100: "#D9E2EC" },
        petrol: { DEFAULT: "#00695C", 700: "#004D40", 600: "#00796B", 100: "#E0F2F1", 50: "#F0FAF9" },
        canvas: "#F6F8FA",
        danger: { DEFAULT: "#B42318", 50: "#FEF3F2" },
        warn: { DEFAULT: "#8A5A00", 50: "#FFF8E6" },
        ok: { DEFAULT: "#05603A", 50: "#ECFDF3" },
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans", "Noto Sans Arabic", "Segoe UI", "Tahoma", "system-ui", "sans-serif"],
      },
      minHeight: { touch: "44px" },
      minWidth: { touch: "44px" },
    },
  },
  plugins: [],
};
