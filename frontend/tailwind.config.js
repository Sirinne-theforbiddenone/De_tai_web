/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
      },
      colors: {
        primary: {
          DEFAULT: '#1E40AF',
          hover: '#1E3A8A',
          light: '#EFF6FF',
        },
        surface: '#F8FAFC',
      },
    },
  },
  plugins: [],
}
