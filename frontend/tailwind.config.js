/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'system-ui', '-apple-system', 'sans-serif'],
        serif: ['"Newsreader"', 'Georgia', 'serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        paper: '#F7F6F2',
        rail: '#EFECE6',
        surface: '#FFFFFF',
        hairline: '#E4E1D8',
        ink: {
          DEFAULT: '#18181B',
          muted: '#52525B',
          subtle: '#71717A',
        },
        cobalt: {
          50: '#EFF4FF',
          100: '#DBE6FE',
          600: '#1D4ED8',
          700: '#1E40AF',
          800: '#1E3A8A',
        },
      },
    },
  },
  plugins: [],
}
