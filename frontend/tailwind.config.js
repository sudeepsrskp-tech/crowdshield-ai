/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#060913',
        surface: '#0D1322',
        elevated: '#131B2E',
        ink: '#F8FAFC',
        paper: '#060913',
        violet: {
          accent: '#7C3AED',
          glow: '#8B5CF6',
        },
        cyan: {
          accent: '#06B6D4',
          glow: '#22D3EE',
        },
        verified: '#10B981',
        pending: '#F59E0B',
        danger: '#F43F5E',
      },
      fontFamily: {
        display: ['Manrope', 'Inter', 'ui-sans-serif', 'sans-serif'],
        body: ['Inter', 'ui-sans-serif', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      boxShadow: {
        glass: '0 10px 32px rgba(2, 6, 23, 0.45)',
        'violet-soft': '0 4px 20px rgba(124, 58, 237, 0.28)',
      },
    },
  },
  corePlugins: {
    // Preserve semantic index.css layout/reset behavior while migrating pages cleanly
    preflight: false,
  },
}
