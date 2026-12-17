import type { Config } from "tailwindcss";
export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#0f1722", 900: "#17212f", 800: "#243243", 700: "#334457", 600: "#4a5a6d", 500: "#66768a", 400: "#8b98a8", 300: "#b5bfcb", 200: "#d8dee6", 100: "#eceff3", 50: "#f6f7f9" },
        navy: { 900: "#102a4c", 800: "#163a66", 700: "#1d4b82", 600: "#24599b", 500: "#2f6db8", 100: "#e3ecf7", 50: "#f1f5fb" },
      },
      fontFamily: {
        sans: ["-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto", "Noto Sans", "Helvetica Neue", "Arial", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      fontSize: { "2xs": ["11px", "14px"] },
      boxShadow: { card: "0 1px 2px rgba(16,24,40,.04)", pop: "0 8px 24px rgba(16,24,40,.12)" },
    },
  },
  plugins: [],
} satisfies Config;
