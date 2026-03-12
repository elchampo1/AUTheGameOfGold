import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        parchment: "#d8c0a0",
        wine: "#601f1d",
        brass: "#c79842",
        pine: "#34552f",
        midnight: "#111318",
        slatepanel: "#1b1f29"
      },
      boxShadow: {
        board: "0 30px 80px rgba(0,0,0,0.45)",
        token: "0 8px 16px rgba(0,0,0,0.28)",
        glow: "0 0 35px rgba(236, 188, 84, 0.45)"
      },
      backgroundImage: {
        parchment: "radial-gradient(circle at 20% 20%, rgba(255,241,213,0.12), transparent 28%), radial-gradient(circle at 80% 0%, rgba(255,214,130,0.10), transparent 24%), linear-gradient(180deg, #1a1110 0%, #100d10 100%)"
      }
    }
  },
  plugins: []
} satisfies Config;
