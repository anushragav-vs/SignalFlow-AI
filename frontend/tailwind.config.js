/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        background: '#050709',
        obsidian: {
          950: '#050709',
          900: '#0a0d11',
          850: '#0f1318',
          800: '#141920',
          700: '#1d242d',
        },
        alabaster: {
          50: '#fafbfc',
          100: '#f3f6f8',
          200: '#e6ebef',
          300: '#d0d7de',
        },
        surface: {
          DEFAULT: '#0a0d11',
          elevated: '#0f1318',
          inset: '#06080b',
          card: '#0c1015',
          hover: '#141920',
          light: '#f4f6f8',
        },
        border: {
          DEFAULT: '#1d242d',
          subtle: '#141a21',
          active: '#2c3846',
        },
        brand: {
          teal: '#14b8a6',
          cyan: '#06b6d4',
          blue: '#0ea5e9',
          mint: '#2dd4bf',
        },
        signal: {
          bullish: '#10b981',
          bearish: '#f43f5e',
          neutral: '#64748b',
          noise: '#64748b',
          review: '#f59e0b',
        },
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['Space Grotesk', 'Inter', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      boxShadow: {
        'glow-teal': '0 0 28px -8px rgba(20, 184, 166, 0.28)',
        'glow-cyan': '0 0 24px -8px rgba(6, 182, 212, 0.24)',
        'card': '0 12px 32px -12px rgba(0, 0, 0, 0.6)',
        'editorial': '0 1px 2px rgba(10, 13, 17, 0.06), 0 8px 24px -12px rgba(10, 13, 17, 0.14)',
      },
    },
  },
  plugins: [],
};
