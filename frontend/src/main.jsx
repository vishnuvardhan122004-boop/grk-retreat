import React from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './index.css'

class Boundary extends React.Component {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-ink px-5 text-center text-white">
        <p className="text-2xl">Something went wrong.</p>
        <button className="border border-gold px-5 py-2 text-gold" onClick={() => location.assign('/')}>Reload the site</button>
      </div>
    )
  }
}

// Old versions kept tickets and Google sign-ins on the device; clear them so nothing stale is shown.
try { localStorage.removeItem('grk_my_bookings'); localStorage.removeItem('grk_customer_old') } catch { /* ignore */ }

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Boundary>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </Boundary>
  </React.StrictMode>,
)
