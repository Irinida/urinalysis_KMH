/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#081523',
          900: '#0B1F33',
          800: '#0F2942',
          700: '#173A5B',
          600: '#214E78',
          100: '#E6EEF5',
          50: '#F2F6FA',
        },
        teal: {
          700: '#0F766E',
          600: '#0D9488',
          500: '#14B8A6',
          100: '#CCFBF1',
          50: '#F0FDFA',
        },
        lab: {
          bg: '#F3F5F8',
          surface: '#FFFFFF',
          border: '#E2E8F0',
          muted: '#64748B',
        },
      },
      fontFamily: {
        sans: ['"Segoe UI"', 'Inter', 'Roboto', '"Helvetica Neue"', 'Arial', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px 0 rgba(15, 41, 66, 0.05), 0 1px 3px 0 rgba(15, 41, 66, 0.04)',
      },
    },
  },
  plugins: [],
}
