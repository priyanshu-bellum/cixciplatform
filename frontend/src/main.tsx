import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { initErrorReporting, rootErrorHandlers } from './lib/errorReporting'

// Before the app mounts, so an error while it starts is reported too.
initErrorReporting()

createRoot(document.getElementById('root')!, rootErrorHandlers()).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
