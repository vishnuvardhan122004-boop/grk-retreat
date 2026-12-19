import { useEffect, useRef, useState } from 'react'
import { accountApi } from '../services/api'

let gsi
const loadGsi = () => (gsi ??= new Promise((resolve, reject) => {
  if (window.google?.accounts?.id) return resolve()
  const s = document.createElement('script')
  s.src = 'https://accounts.google.com/gsi/client'
  s.async = true
  s.onload = resolve
  s.onerror = () => reject(new Error('Could not load Google sign-in.'))
  document.head.appendChild(s)
}))

export default function GoogleButton({ clientId, onDone }) {
  const box = useRef(null)
  const [err, setErr] = useState(null)
  useEffect(() => {
    if (!clientId) return
    let alive = true
    loadGsi().then(() => {
      if (!alive || !box.current) return
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: async (resp) => {
          try { onDone?.(await accountApi.google(resp.credential)) } catch (e) { setErr(e.message) }
        },
      })
      window.google.accounts.id.renderButton(box.current, { theme: 'filled_black', size: 'large', shape: 'rectangular', text: 'continue_with', width: Math.min(320, box.current.offsetWidth || 320) })
    }).catch((e) => setErr(e.message))
    return () => { alive = false }
  }, [clientId])
  if (!clientId) return <p className="text-sm text-amber-300">Google sign-in is not set up yet.</p>
  return (<div><div ref={box} className="flex min-h-[44px] justify-center" />{err && <p role="alert" className="mt-2 text-sm text-red-300">{err}</p>}</div>)
}
