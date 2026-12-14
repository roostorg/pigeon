import animate from 'tailwindcss-animate';

/** Coop design system tokens & Tailwind config (mirrors roostorg/coop/client/tailwind.config.mjs). */
export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        'coop-dark-purple': '#2f2745',
        'coop-purple': '#756ab9',
        'coop-lightpurple': '#e4e2ec',
        'coop-success-green': '#4BB543',
        'coop-alert-red': '#f1483b',
        indigo: {
          50: '#ecefff',
          100: '#dde2ff',
          200: '#c2c9ff',
          300: '#9ca4ff',
          400: '#7675ff',
          500: '#7165FF',
          600: '#5436f5',
          700: '#482ad8',
          800: '#482ad8',
          900: '#332689',
          950: '#201650',
        },
      },
      boxShadow: {
        'focus-indigo': '0px 0px 0px 4px rgba(113, 101, 255, 0.25)',
      },
      fontFamily: {
        sans: ['Manrope', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
    },
  },
  plugins: [animate],
};
