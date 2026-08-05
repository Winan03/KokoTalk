import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'
import App from './App.tsx'

// Aplicar el tema guardado antes del primer paint (evita flash).
const saved = localStorage.getItem('kokotalk_theme')
if (saved === 'light' || saved === 'dark') {
  document.documentElement.dataset.theme = saved
} else if (window.matchMedia?.('(prefers-color-scheme: dark)').matches) {
  document.documentElement.dataset.theme = 'dark'
}

createRoot(document.getElementById('app')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
