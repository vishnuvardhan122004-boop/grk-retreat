import { useState } from 'react'
import { guestApi } from '../services/api'

const PHONE = /^[6-9][0-9]{9}$/
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const NAME = /^\p{L}[\p{L}\p{M} .'-]*$/u
const ten = (v) => { const d = v.replace(/\D/g, ''); return d.length === 12 && d.startsWith('91') ? d.slice(2) : d.length === 11 && d.startsWith('0') ? d.slice(1) : d }

export default function AuthForm({ onDone }) {
  const [mode, setMode] = useState('login')
  const [f, setF] = useState({ name: '', phone: '', email: '', password: '' })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const reg = mode === 'register'
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const ok = PHONE.test(ten(f.phone)) && f.password.length >= (reg ? 8 : 1)
    && (!reg || (f.name.trim().length >= 2 && NAME.test(f.name.trim()) && EMAIL.test(f.email.trim())))

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setMsg(null)
    try {
      const phone = ten(f.phone)
      if (reg) await guestApi.register({ name: f.name.trim(), phone, email: f.email.trim(), password: f.password })
      else await guestApi.login(phone, f.password)
      onDone?.()
    } catch (x) { setMsg(x.message) } finally { setBusy(false) }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <div className="flex border-b border-white/10" role="tablist">
        {[['login', 'Log in'], ['register', 'Create account']].map(([k, l]) => (
          <button type="button" key={k} role="tab" aria-selected={mode === k} onClick={() => { setMode(k); setMsg(null) }}
            className={`min-h-[44px] flex-1 text-sm ${mode === k ? 'border-b-2 border-gold text-gold' : 'text-neutral-400'}`}>{l}</button>
        ))}
      </div>
      {reg && (
        <>
          <div><label htmlFor="a-name" className="mb-2 block text-sm text-neutral-400">Full name</label>
            <input id="a-name" className="input" autoComplete="name" maxLength={60} value={f.name} onChange={set('name')} /></div>
          <div><label htmlFor="a-email" className="mb-2 block text-sm text-neutral-400">Email address</label>
            <input id="a-email" className="input" type="email" autoComplete="email" maxLength={100} value={f.email} onChange={set('email')} /></div>
        </>
      )}
      <div><label htmlFor="a-phone" className="mb-2 block text-sm text-neutral-400">Mobile number</label>
        <input id="a-phone" className="input" type="tel" inputMode="numeric" autoComplete="username" maxLength={15} value={f.phone} onChange={set('phone')} /></div>
      <div><label htmlFor="a-pass" className="mb-2 block text-sm text-neutral-400">Password{reg ? ' (at least 8 characters, not only digits)' : ''}</label>
        <input id="a-pass" className="input" type="password" autoComplete={reg ? 'new-password' : 'current-password'} maxLength={128} value={f.password} onChange={set('password')} /></div>
      {msg && <p role="alert" className="text-sm text-red-300">{msg}</p>}
      <button className="btn btn-gold w-full" disabled={busy || !ok}>{busy ? 'Please wait…' : reg ? 'Create account' : 'Log in'}</button>
      {!reg && <p className="text-xs text-neutral-500">Forgot your password? Ask the organiser to reset it; they will give you a temporary one.</p>}
    </form>
  )
}
