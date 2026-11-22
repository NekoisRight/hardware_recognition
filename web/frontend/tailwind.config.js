/** Tailwind 配置：仅做工具类补充，视觉系统以 src/style.css 为主。 */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  theme: {
    extend: {
      colors: {
        parchment: '#F4F1EA',
        panel: '#EAE5D9',
        carbon: '#18181B',
        graphite: '#57534E',
        vermilion: '#C2410C',
        signal: '#15803D',
      },
      fontFamily: {
        serif: ['"Playfair Display"', '"Noto Serif SC"', 'Songti SC', 'serif'],
        sans: ['Inter', '"PingFang SC"', '"Microsoft YaHei"', 'sans-serif'],
        mono: ['"JetBrains Mono"', '"Fira Code"', 'monospace'],
      },
      boxShadow: {
        hard: '4px 4px 0 #18181B',
      },
    },
  },
  plugins: [],
}
