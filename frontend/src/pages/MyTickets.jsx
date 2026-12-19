import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Navbar from '../components/Navbar'
import GoogleButton from '../components/GoogleButton'
import { Loading } from '../components/Status'
import { useCustomer } from '../hooks/useCustomer'
import { accountApi, api, myBookings } from '../services/api'

const link = (b) => `/booking/${b.reference}?token=${encodeURIComponent(b.token || b.access_token)}`

function Card({ b }) {
  return (
    <Link to={link(b)} className="block border border-white/15 p-5 transition hover:border-gold">
      <p className="font-display text-3xl text-gold">{b.serials || b.reference}</p>
      <p className="mt-1 text-neutral-300">{b.event || 'GRK Retreat'}{b.quantity ? ` · ${b.quantity} ${b.quantity > 1 ? 'guests' : 'guest'}` : ''}</p>
      <p className="mt-1 font-mono text-xs text-neutral-500">{b.reference}</p>
    </Link>
  )
}

export default function MyTickets() {
  const acct = useCustomer()
  const [list, setList] = useState(null)
  const [err, setErr] = useState(null)
  const [form, setForm] = useState({ email: '', phone: '' })
  const [found, setFound] = useState(null)
  const [busy, setBusy] = useState(false)
  const [findErr, setFindErr] = useState(null)

  useEffect(() => {
    if (!acct.config) return
    setErr(null)
    // Tickets from the Google account (if signed in) plus tickets remembered on this device.
    const mine = acct.signedIn ? accountApi.bookings().catch((e) => { setErr(e.message); return [] }) : Promise.resolve([])
    const local = Promise.all(myBookings.all().map((m) => api.getBooking(m.reference, m.token).then((b) => ({ ...b, token: m.token })).catch(() => null)))
      .then((r) => r.filter((b) => b && b.status === 'paid'))
    Promise.all([mine, local]).then(([a, l]) => {
      const seen = new Set(a.map((b) => b.reference))
      setList([...a, ...l.filter((b) => !seen.has(b.reference))])
    })
  }, [acct.config, acct.signedIn])

  async function find(e) {
    e.preventDefault()
    setBusy(true); setFindErr(null); setFound(null)
    try {
      const r = await api.findBookings(form.email.trim(), form.phone.trim())
      setFound(r)
      r.forEach((b) => myBookings.add(b.reference, b.access_token))
    } catch (x) { setFindErr(x.status === 429 ? 'Too many attempts. Please wait a minute and try again.' : x.message) } finally { setBusy(false) }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-xl px-5 pb-20 pt-28">
        <h1 className="text-4xl text-white">My tickets</h1>
        {!acct.config && <Loading />}
        {acct.config?.google_enabled && !acct.signedIn && (
          <section className="mt-8 space-y-3">
            <p className="eyebrow">Sign in with Google</p>
            <p className="text-sm text-neutral-400">Use the Google account you booked with.</p>
            <GoogleButton clientId={acct.config.google_client_id} />
          </section>
        )}
        {acct.signedIn && (
          <p className="mt-3 text-sm text-neutral-400">{acct.customer?.email} · <button className="underline" onClick={acct.signOut}>Sign out</button></p>
        )}
        {err && <p role="alert" className="mt-6 text-red-300">{err}</p>}
        {list && list.length > 0 && (
          <section className="mt-8 space-y-3" aria-label="Your tickets">
            <p className="eyebrow">Your tickets</p>
            {list.map((b) => <Card key={b.reference} b={b} />)}
          </section>
        )}
        {acct.config && (
          <section className="mt-10">
            <p className="eyebrow">{acct.config.google_enabled ? 'Or find by your details' : 'Find my booking'}</p>
            <p className="mt-2 text-sm text-neutral-400">Enter the mobile number and email you used when booking. Both must match.</p>
            <form onSubmit={find} className="mt-4 space-y-3">
              <input className="input" type="tel" inputMode="tel" autoComplete="tel" placeholder="Mobile number" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              <input className="input" type="email" autoComplete="email" placeholder="Email address" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
              <button className="btn btn-gold w-full" disabled={busy || !form.email || !form.phone}>{busy ? 'Searching…' : 'Find my tickets'}</button>
            </form>
            {findErr && <p role="alert" className="mt-4 text-sm text-red-300">{findErr}</p>}
            {found && found.length === 0 && <p className="mt-4 text-neutral-400">No paid booking found for those details. Check the number and email, or contact the organiser.</p>}
            {found && found.length > 0 && <div className="mt-5 space-y-3">{found.map((b) => <Card key={b.reference} b={b} />)}</div>}
            {list && list.length === 0 && !found && <p className="mt-6 text-neutral-500">No tickets on this device yet. <Link to="/book" className="text-gold underline">Book your ticket</Link></p>}
          </section>
        )}
      </main>
    </>
  )
}
