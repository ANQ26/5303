/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // 默认主题
        default: {
          bg: '#f8fafc',
          surface: '#ffffff',
          primary: '#3b82f6',
          text: '#1e293b',
          textSecondary: '#64748b',
          border: '#e2e8f0',
        },
        // 平静主题 - 用于困惑、沮丧状态
        calming: {
          bg: '#f0fdf4',
          surface: '#ffffff',
          primary: '#22c55e',
          text: '#14532d',
          textSecondary: '#166534',
          border: '#bbf7d0',
        },
        // 活力主题 - 用于兴奋、无聊状态
        energizing: {
          bg: '#fff7ed',
          surface: '#ffffff',
          primary: '#f97316',
          text: '#7c2d12',
          textSecondary: '#9a3412',
          border: '#fed7aa',
        },
        // 专注主题 - 用于专注、理解状态
        focused: {
          bg: '#eff6ff',
          surface: '#ffffff',
          primary: '#6366f1',
          text: '#1e1b4b',
          textSecondary: '#312e81',
          border: '#c7d2fe',
        },
      },
      animation: {
        'pulse-slow': 'pulse 3s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'bounce-slow': 'bounce 2s infinite',
        'fade-in': 'fadeIn 0.5s ease-in',
        'slide-up': 'slideUp 0.3s ease-out',
        'glow': 'glow 2s ease-in-out infinite alternate',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(10px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        glow: {
          '0%': { boxShadow: '0 0 5px rgba(99, 102, 241, 0.3)' },
          '100%': { boxShadow: '0 0 20px rgba(99, 102, 241, 0.6)' },
        },
      },
    },
  },
  plugins: [],
}
