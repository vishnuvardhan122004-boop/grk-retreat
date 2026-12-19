import { useEffect, useState } from 'react'
import { accountApi, customerSession } from '../services/api'

// Public sign-in settings come from the API, so no frontend env var is needed for the Google client id.
export function useCustomer() {
  const [session, setSession] = useState(customerSession.get())
  const [config, setConfig] = useState(null)
  useEffect(() => {
    const sync = () => setSession(customerSession.get())
    window.addEventListener('grk-customer', sync)
    accountApi.config().then(setConfig).catch(() => setConfig({ login_required: false, google_client_id: '' }))
    // Refresh profile (phone status) from the server when a session exists.
    if (customerSession.get()?.session) accountApi.me().then((customer) => customerSession.set({ ...customerSession.get(), customer })).catch(() => {})
    return () => window.removeEventListener('grk-customer', sync)
  }, [])
  return { config, customer: session?.customer || null, signedIn: !!session?.session, signOut: () => customerSession.clear() }
}
