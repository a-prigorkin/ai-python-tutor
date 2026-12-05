/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./app/templates/**/*.html",
    "./app/static/js/**/*.js"
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Avenir Next", "SF Pro Rounded", "Trebuchet MS", "Segoe UI", "sans-serif"],
        mono: ["SFMono-Regular", "Menlo", "Monaco", "Consolas", "monospace"]
      },
      colors: {
        teacher: {
          sand: "#f5efe3",
          teal: "#0f766e",
          amber: "#f59e0b"
        }
      },
      boxShadow: {
        card: "0 20px 40px rgba(97, 71, 31, 0.12)"
      }
    }
  },
  plugins: []
};

