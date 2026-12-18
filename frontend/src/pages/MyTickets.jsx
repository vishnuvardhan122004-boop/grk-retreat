import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import Navbar from '../components/Navbar'
import { api, myBookings } from '../services/api'

const link = (b) => `/booking/${b.reference}?token=${encodeURIComponent(b.token || b.access_token)}`

function Card({ b }) {
  return (
    <Link to={link(b)} className="block border border-white/15 p-5 transition hover:border-gold">
      <p className="font-display text-3xl text-gold">{b.serials || b.reference}</p>
      <p className="mt-1 text-neutral-300">{b.event || 'GRK Retreat'}{b.quantity ? ` · ${b.quantity} ${b.quantity > 1 ? 'guests' : 'guest'}` : ''}</p>
      <p className="mt-1 font-mono text-xs text-neutral-500">{b.reference}{b.status && b.status !== 'paid' ? ` · ${b.status}` : ''}</p>
    </Link>
  )
}

export default function MyTickets() {
  const [saved, setSaved] = useState([])
  const [form, setForm] = useState({ email: '', phone: '' })
  const [found, setFound] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)

  useEffect(() => {
    // Refresh remembered bookings from the server (status, serials); skip ones that no longer resolve.
    Promise.all(myBookings.all().map((m) => api.getBooking(m.reference, m.token).then((b) => ({ ...b, token: m.token })).catch(() => null)))
      .then((r) => setSaved(r.filter((b) => b && b.status === 'paid')))
  }, [])

  async function find(e) {
    e.preventDefault()
    setBusy(true); setErr(null); setFound(null)
    try {
      const r = await api.findBookings(form.email.trim(), form.phone.trim())
      setFound(r)
      r.forEach((b) => myBookings.add(b.reference, b.access_token))
    } catch (x) { setErr(x.status === 429 ? 'Too many attempts. Please wait a minute and try again.' : x.message) } finally { setBusy(false) }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-xl px-5 pb-20 pt-28">
        <h1 className="text-4xl text-white">My tickets</h1>
        {saved.length > 0 && (
          <section className="mt-8 space-y-3" aria-label="Tickets on this device">
            <p className="eyebrow">On this device</p>
            {saved.map((b) => <Card key={b.reference} b={b} />)}
          </section>
        )}
        <section className="mt-10">
          <p className="eyebrow">Find my booking</p>
          <p className="mt-2 text-sm text-neutral-400">Enter the mobile number and email you used when booking. Both must match.</p>
          <form onSubmit={find} className="mt-4 space-y-3">
            <input className="input" type="tel" inputMode="tel" autoComplete="tel" placeholder="Mobile number" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            <input className="input" type="email" autoComplete="email" placeholder="Email address" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            <button className="btn btn-gold w-full" disabled={busy || !form.email || !form.phone}>{busy ? 'Searching…' : 'Find my tickets'}</button>
          </form>
          {err && <p role="alert" className="mt-4 text-sm text-red-300">{err}</p>}
          {found && found.length === 0 && <p className="mt-4 text-neutral-400">No paid booking found for those details. Check the number and email, or contact the organiser.</p>}
          {found && found.length > 0 && <div className="mt-5 space-y-3">{found.map((b) => <Card key={b.reference} b={b} />)}</div>}
        </section>
      </main>
    </>
  )
}
