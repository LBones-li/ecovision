import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'antd/dist/reset.css'

import App from '@/App'
import '@/i18n'
import '@/styles/global.css'

// Mock 先行（RF-M0）：仅 `--mode mock`（npm run mock）启用 MSW；npm run dev 走真实后端（Vite proxy）
async function enableMocking() {
  if (import.meta.env.MODE === 'mock') {
    const { worker } = await import('@/mocks/browser')
    return worker.start({ onUnhandledRequest: 'bypass' })
  }
}

void enableMocking().then(() => {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
})
