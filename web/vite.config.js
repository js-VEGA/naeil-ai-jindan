// Vite 설정: React 플러그인만 쓴다. 빌드 결과는 dist/ (Vercel 이 이 폴더를 그대로 올린다)
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
})
