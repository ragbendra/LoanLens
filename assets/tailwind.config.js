/** Colours are CSS variables (see input.css), so dark mode needs no extra classes. */
const token = (name) => `var(--${name})`;
const sans = ['"IBM Plex Sans"', "system-ui", "sans-serif"];

module.exports = {
  content: ["../apps/web/templates/**/*.html", "../apps/web/static/web/*.js"],
  theme: {
    extend: {
      colors: Object.fromEntries(
        [
          "bg", "surface", "subtle", "text", "muted", "line",
          "accent", "on-accent", "accent-soft", "on-accent-soft",
          "over", "over-soft", "on-over-soft",
          "under", "under-soft", "on-under-soft",
        ].map((name) => [name, token(name)]),
      ),
      fontFamily: { sans, mono: ['"IBM Plex Mono"', "ui-monospace", "monospace"] },
      borderRadius: { DEFAULT: "8px", sm: "4px" },
    },
  },
  plugins: [require("@tailwindcss/forms")],
};
