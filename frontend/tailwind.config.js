/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: ['"Space Grotesk"', "ui-sans-serif", "system-ui", "sans-serif"],
        sans: ['"Inter"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        storm: { 950: "#05080f", 900: "#0a101c", 850: "#0e1626", 800: "#131d31", 700: "#1c2a45", 600: "#2a3c5f" },
        rain: { 300: "#9bd8ff", 400: "#5cc3ff", 500: "#2aa9f5" },
        risk: { high: "#ff5d6c", med: "#ffa94d", low: "#3ddc97" },
      },
      keyframes: {
        floaty: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-6px)" } },
        fadeup: { from: { opacity: 0, transform: "translateY(10px)" }, to: { opacity: 1, transform: "none" } },
        pulseRing: { "0%": { boxShadow: "0 0 0 0 rgba(255,93,108,.5)" }, "100%": { boxShadow: "0 0 0 14px rgba(255,93,108,0)" } },
      },
      animation: {
        floaty: "floaty 6s ease-in-out infinite",
        fadeup: "fadeup .5s ease-out both",
        pulseRing: "pulseRing 1.8s ease-out infinite",
      },
    },
  },
  plugins: [],
};
