import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/manrope'
import '@fontsource-variable/inter'
import './index.css'
import App from './App.jsx'
import { SessionGate } from './components/SessionGate.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <SessionGate><App /></SessionGate>
  </StrictMode>,
)
