import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        serif: ["var(--font-serif)", "Georgia", "serif"],
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
        jakarta: ["var(--font-jakarta)", "var(--font-sans)", "system-ui", "sans-serif"],
        jmono: ["var(--font-jetbrains)", "var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#F8FAFC",
        surface: "#FFFFFF",
        ink: "#0F172A",
        muted: "#475569",
        accent: "#2563EB",
        accentDark: "#1D4ED8",
        emeraldBrand: "#10B981",
        danger: "#DC2626",
        warning: "#D97706",
        ai: "#7C3AED",
        success: "#16A34A",
      },
    },
  },
  plugins: [],
};

export default config;
