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
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        serif: ["var(--font-sans)", "system-ui", "sans-serif"],
        jakarta: ["var(--font-sans)", "system-ui", "sans-serif"],
      },
      colors: {
        canvas: "#F7F9FC",
        surface: "#FFFFFF",
        ink: "#0B1120",
        muted: "#334155",
        accent: "#2563EB",
        accentDark: "#1D4ED8",
        emeraldBrand: "#10B981",
        danger: "#DC2626",
        warning: "#F59E0B",
      },
    },
  },
  plugins: [],
};

export default config;
