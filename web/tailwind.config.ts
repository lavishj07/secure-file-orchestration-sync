import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#07090f",
          900: "#0c1018",
          800: "#121826",
          700: "#1a2233",
          600: "#243044",
        },
        mist: {
          50: "#f6f7fb",
          100: "#eef1f7",
          200: "#dce3ef",
        },
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(59,130,246,0.18), 0 20px 50px -20px rgba(59,130,246,0.35)",
        card: "0 1px 0 rgba(255,255,255,0.04), 0 18px 40px -24px rgba(0,0,0,0.7)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
