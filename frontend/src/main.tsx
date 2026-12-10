import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { initErrorReporting, rootErrorHandlers } from './lib/errorReporting'

// Before the app mounts, so an error while it starts is reported too.
initErrorReporting()

// After a deploy, a page opened before it asks for code files that no longer exist and the
// screen shows "ran into a problem". Reload once to fetch the new files (TASK-075).
window.addEventListener('vite:preloadError', (event) => {
  try {
    const last = Number(sessionStorage.getItem('cixci-chunk-reload') || 0)
    if (Date.now() - last < 60_000) return  // already reloaded; let the error show
    sessionStorage.setItem('cixci-chunk-reload', String(Date.now()))
  } catch { /* storage blocked: still reload once */ }
  event.preventDefault()
  window.location.reload()
})

createRoot(document.getElementById('root')!, rootErrorHandlers()).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
