import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Navbar from '../components/Navbar'
import AuthForm from '../components/AuthForm'
import { useGuest } from '../hooks/useGuest'
import { api, guestApi } from '../services/api'

const link = (b) => `/booking/${b.reference}?token=${encodeURIComponent(b.token || b.access_token)}`

function Card({ b }) {
  return (
    <Link to={link(b)} className="block border border-white/15 p-5 transition hover:border-gold">
      <p className="font-display text-3xl text-gold">{b.awaiting ? 'Awaiting confirmation' : b.serials || b.reference}</p>
      <p className="mt-1 text-neutral-300">{b.event || 'GRK Retreat'}{b.quantity ? ` · ${b.quantity} ${b.quantity > 1 ? 'guests' : 'guest'}` : ''}</p>
      <p className="mt-1 font-mono text-xs text-neutral-500">{b.reference}</p>
    </Link>
  )
}

function ChangePassword({ forced }) {
  const [f, setF] = useState({ old: '', next: '' })
  const [m, setM] = useState(null)
  const [busy, setBusy] = useState(false)
  async function go(e) {
    e.preventDefault(); setBusy(true); setM(null)
    try { await guestApi.changePassword(f.old, f.next); setF({ old: '', next: '' }); setM({ ok: true, t: 'Password changed.' }) }
    catch (x) { setM({ ok: false, t: x.message }) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={go} className={`mt-8 space-y-3 border p-5 ${forced ? 'border-gold' : 'border-white/15'}`}>
      <p className="text-white">{forced ? 'Please set a new password' : 'Change password'}</p>
      {forced && <p className="text-sm text-neutral-400">The organiser gave you a temporary password. Choose your own now.</p>}
      <input className="input" type="password" autoComplete="current-password" placeholder={forced ? 'Temporary password' : 'Current password'} value={f.old} onChange={(e) => setF({ ...f, old: e.target.value })} />
      <input className="input" type="password" autoComplete="new-password" placeholder="New password (at least 8 characters)" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} />
      {m && <p role="status" className={`text-sm ${m.ok ? 'text-green-300' : 'text-red-300'}`}>{m.t}</p>}
      <button className="btn btn-gold w-full" disabled={busy || !f.old || f.next.length < 8}>{busy ? 'Saving…' : 'Save new password'}</button>
    </form>
  )
}

function Mine({ guest }) {
  const [list, setList] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => { guestApi.myBookings().then(setList).catch((e) => setErr(e.message)) }, [])
  const c = guest.customer
  return (
    <>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-neutral-300">{c.name} <span className="text-neutral-500">· {c.phone}</span></p>
        <button className="text-sm text-gold underline" onClick={() => guestApi.logout()}>Log out</button>
      </div>
      {c.must_change_password && <ChangePassword forced />}
      <div className="mt-6 space-y-3">
        {err && <p role="alert" className="text-sm text-red-300">{err}</p>}
        {!list && !err && <p className="text-neutral-400">Loading…</p>}
        {list && list.length === 0 && <p className="text-neutral-400">No paid bookings on this account yet. <Link to="/book" className="text-gold underline">Book tickets</Link></p>}
        {list && list.map((b) => <Card key={b.reference} b={b} />)}
      </div>
      {!c.must_change_password && <ChangePassword />}
    </>
  )
}

export default function MyTickets() {
  const guest = useGuest()
  const [form, setForm] = useState({ email: '', phone: '' })
  const [found, setFound] = useState(null)
  const [busy, setBusy] = useState(false)
  const [findErr, setFindErr] = useState(null)

  async function find(e) {
    e.preventDefault()
    setBusy(true); setFindErr(null); setFound(null)
    try {
      const r = await api.findBookings(form.email.trim(), form.phone.trim())
      setFound(r)
    } catch (x) { setFindErr(x.status === 429 ? 'Too many attempts. Please wait a minute and try again.' : x.message) } finally { setBusy(false) }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-xl px-5 pb-20 pt-28">
        <h1 className="text-4xl text-white">My tickets</h1>
        {guest ? <Mine guest={guest} /> : <div className="mt-6"><AuthForm /></div>}
        {!guest && (
          <section className="mt-12 border-t border-white/10 pt-8">
            <p className="eyebrow">Booked before accounts existed?</p>
            <p className="mt-2 text-sm text-neutral-400">Enter the mobile number and email you used when booking. Both must match.</p>
            <form onSubmit={find} className="mt-4 space-y-3">
              <input className="input" type="tel" inputMode="tel" autoComplete="tel" placeholder="Mobile number" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              <input className="input" type="email" autoComplete="email" placeholder="Email address" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
              <button className="btn btn-gold w-full" disabled={busy || !form.email || !form.phone}>{busy ? 'Searching…' : 'Find my tickets'}</button>
            </form>
            {findErr && <p role="alert" className="mt-4 text-sm text-red-300">{findErr}</p>}
            {found && found.length === 0 && <p className="mt-4 text-neutral-400">No paid booking found for those details. Check the number and email, or contact the organiser.</p>}
            {found && found.length > 0 && <div className="mt-5 space-y-3">{found.map((b) => <Card key={b.reference} b={b} />)}</div>}
          </section>
        )}
      </main>
    </>
  )
}
