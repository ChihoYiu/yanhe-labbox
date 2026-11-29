import type { Config } from 'tailwindcss';
import animate from 'tailwindcss-animate';

const config: Config = {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        surface: 'var(--surface)',
        border: 'var(--border)',
        paper: {
          DEFAULT: 'var(--paper)',
          2: 'var(--paper-2)',
          3: 'var(--paper-3)',
        },
        rule: 'var(--rule)',
        focus: 'var(--focus)',
        ink: {
          DEFAULT: 'var(--text)',
          secondary: 'var(--text-secondary)',
          muted: 'var(--text-muted)',
        },
        accent: {
          DEFAULT: 'var(--accent)',
          hover: 'var(--accent-hover)',
          contrast: 'var(--accent-contrast)',
          soft: 'var(--accent-soft)',
          border: 'var(--accent-border)',
          ring: 'var(--accent-ring)',
          ink: 'var(--accent-ink)',
        },
        success: {
          DEFAULT: 'var(--success)',
          soft: 'var(--success-soft)',
          border: 'var(--success-border)',
        },
        warn: {
          DEFAULT: 'var(--warn)',
          soft: 'var(--warn-soft)',
          border: 'var(--warn-border)',
        },
        error: {
          DEFAULT: 'var(--error)',
          hover: 'var(--error-hover)',
          soft: 'var(--error-soft)',
          border: 'var(--error-border)',
        },
        overlay: 'var(--overlay)',
        skeleton: {
          base: 'var(--skeleton-base)',
          highlight: 'var(--skeleton-highlight)',
        },
      },
      borderColor: {
        DEFAULT: 'var(--border)',
      },
      fontFamily: {
        sans: ['DengXian', '"等线"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans CJK SC"', 'sans-serif'],
        body: ['DengXian', '"等线"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans CJK SC"', 'sans-serif'],
        serif: ['DengXian', '"等线"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans CJK SC"', 'sans-serif'],
        display: ['DengXian', '"等线"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans CJK SC"', 'sans-serif'],
        mono: ['DengXian', '"等线"', '"Microsoft YaHei"', '"PingFang SC"', '"Noto Sans CJK SC"', 'sans-serif'],
      },
      borderRadius: {
        sm: '4px',
        DEFAULT: '6px',
        md: '8px',
        lg: '10px',
      },
      boxShadow: {
        sm: '0 1px 2px rgba(0, 0, 0, 0.04)',
        md: '0 8px 24px rgba(0, 0, 0, 0.06)',
      },
      transitionTimingFunction: {
        standard: 'cubic-bezier(.2,0,0,1)',
      },
      transitionDuration: {
        fast: '150ms',
        base: '200ms',
        slow: '250ms',
      },
      keyframes: {
        shimmer: {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
        'pulse-highlight': {
          '0%': {
            boxShadow: '0 0 0 0 var(--accent-ring)',
            backgroundColor: 'var(--accent-soft)',
          },
          '55%': {
            boxShadow: '0 0 0 6px var(--accent-ring)',
            backgroundColor: 'var(--accent-soft)',
          },
          '100%': {
            boxShadow: '0 0 0 10px transparent',
            backgroundColor: 'var(--accent-soft)',
          },
        },
      },
      animation: {
        shimmer: 'shimmer 1.6s linear infinite',
        'pulse-highlight': 'pulse-highlight 1.2s cubic-bezier(.2,0,0,1) forwards',
      },
    },
  },
  plugins: [animate],
};

export default config;