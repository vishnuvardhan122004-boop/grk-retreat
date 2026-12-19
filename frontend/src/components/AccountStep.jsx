import { useEffect, useState } from 'react'
import { BadgeCheck } from 'lucide-react'
import GoogleButton from './GoogleButton'
import { accountApi } from '../services/api'

// Step: sign in with Google, then confirm the mobile number with an SMS code. Server enforces both.
export default function AccountStep({ clientId, customer, smsOn, onChange, onSignOut }) {
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  const [wait, setWait] = useState(0)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)

  useEffect(() => { if (wait <= 0) return; const t = setTimeout(() => setWait(wait - 1), 1000); return () => clearTimeout(t) }, [wait])

  if (!customer) return (
    <div className="space-y-4">
      <p className="text-neutral-300">Sign in so your tickets stay safe in your account and you can reopen them any time.</p>
      <GoogleButton clientId={clientId} onDone={() => onChange?.()} />
    </div>
  )

  const ready = smsOn ? customer.phone_verified : !!customer.phone

  if (ready && !editing) return (
    <div className="space-y-3 border border-white/15 p-5">
      <p className="flex items-center gap-2 text-green-300"><BadgeCheck size={20} />{smsOn ? 'Verified' : 'Signed in with Google'}</p>
      <p className="text-white">{customer.name || customer.email}</p>
      <p className="text-sm text-neutral-400">{customer.email} · +91 {customer.phone}</p>
      <p className="flex gap-4 text-sm text-neutral-400">{!smsOn && <button className="underline" onClick={() => setEditing(true)}>Change number</button>}<button className="underline" onClick={onSignOut}>Use a different account</button></p>
    </div>
  )

  if (!smsOn) return (
    <div className="space-y-4">
      <p className="text-neutral-300">Signed in as <strong className="text-white">{customer.email}</strong>. <button className="text-sm underline" onClick={onSignOut}>Not you?</button></p>
      <form className="space-y-3" onSubmit={savePhone}>
        <label htmlFor="ph2" className="block text-xs uppercase tracking-wider text-neutral-500">Mobile number</label>
        <div className="flex gap-2">
          <span className="input flex !w-16 items-center justify-center text-neutral-400">+91</span>
          <input id="ph2" className="input" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder="10-digit number" value={phone} maxLength={13} onChange={(e) => setPhone(e.target.value)} />
        </div>
        <p className="text-xs text-neutral-500">We use it to contact you about your booking.</p>
        <button className="btn btn-gold w-full" disabled={busy || phone.replace(/\D/g, '').length < 10}>{busy ? 'Saving…' : 'Save and continue'}</button>
      </form>
      {msg && <p role="alert" className="text-sm text-red-300">{msg}</p>}
    </div>
  )

  async function savePhone(e) {
    e.preventDefault()
    setBusy(true); setMsg(null)
    try { await accountApi.setPhone(phone); setEditing(false); onChange?.() } catch (x) { setMsg(x.message) } finally { setBusy(false) }
  }

  async function send() {
    setBusy(true); setMsg(null)
    try { await accountApi.sendCode(phone); setSent(true); setWait(30); setCode('') } catch (e) { setMsg(e.message) } finally { setBusy(false) }
  }
  async function verify(e) {
    e.preventDefault()
    setBusy(true); setMsg(null)
    try { await accountApi.verifyCode(phone, code); onChange?.() } catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="space-y-4">
      <p className="text-neutral-300">Signed in as <strong className="text-white">{customer.email}</strong>. <button className="text-sm underline" onClick={onSignOut}>Not you?</button></p>
      <div>
        <label htmlFor="ph" className="mb-1 block text-xs uppercase tracking-wider text-neutral-500">Mobile number</label>
        <div className="flex gap-2">
          <span className="input flex !w-16 items-center justify-center text-neutral-400">+91</span>
          <input id="ph" className="input" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder="10-digit number" value={phone} maxLength={13}
            onChange={(e) => setPhone(e.target.value)} disabled={sent && wait > 0} />
        </div>
      </div>
      {!sent ? (
        <button className="btn btn-gold w-full" disabled={busy || phone.replace(/\D/g, '').length < 10} onClick={send}>{busy ? 'Sending…' : 'Send code by SMS'}</button>
      ) : (
        <form onSubmit={verify} className="space-y-3">
          <label htmlFor="otp" className="block text-xs uppercase tracking-wider text-neutral-500">6-digit code</label>
          <input id="otp" className="input text-center text-2xl tracking-[0.5em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
          <button className="btn btn-gold w-full" disabled={busy || code.length !== 6}>{busy ? 'Checking…' : 'Verify'}</button>
          <button type="button" className="w-full text-sm text-neutral-400 underline disabled:no-underline disabled:opacity-60" disabled={wait > 0 || busy} onClick={send}>{wait > 0 ? `Resend code in ${wait}s` : 'Resend code'}</button>
        </form>
      )}
      {msg && <p role="alert" className="text-sm text-red-300">{msg}</p>}
    </div>
  )
}
