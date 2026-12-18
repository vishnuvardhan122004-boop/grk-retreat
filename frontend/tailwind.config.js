export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: { ink: '#0b0b0d', coal: '#141417', ash: '#1d1d22', gold: { DEFAULT: '#c9a45c', soft: '#e3c98f' } },
      fontFamily: { display: ['"Playfair Display"', 'serif'], sans: ['Inter', 'system-ui', 'sans-serif'] },
    },
  },
  plugins: [],
}
