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

  useEffect(() => {
    if (!acct.config) return
    setErr(null)
    if (acct.config.login_required) {
      if (!acct.signedIn) return setList(null)
      accountApi.bookings().then(setList).catch((e) => setErr(e.message))
    } else {
      // Login not enabled: only tickets remembered on this device.
      Promise.all(myBookings.all().map((m) => api.getBooking(m.reference, m.token).then((b) => ({ ...b, token: m.token })).catch(() => null)))
        .then((r) => setList(r.filter((b) => b && b.status === 'paid')))
    }
  }, [acct.config, acct.signedIn])

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-xl px-5 pb-20 pt-28">
        <h1 className="text-4xl text-white">My tickets</h1>
        {!acct.config && <Loading />}
        {acct.config?.login_required && !acct.signedIn && (
          <section className="mt-8 space-y-4">
            <p className="text-neutral-300">Sign in with the Google account you booked with to see your tickets on any phone.</p>
            <GoogleButton clientId={acct.config.google_client_id} />
          </section>
        )}
        {acct.signedIn && (
          <p className="mt-3 text-sm text-neutral-400">{acct.customer?.email} · <button className="underline" onClick={acct.signOut}>Sign out</button></p>
        )}
        {err && <p role="alert" className="mt-6 text-red-300">{err}</p>}
        {list && (
          <section className="mt-8 space-y-3" aria-label="Your tickets">
            {list.length === 0 && (
              <p className="text-neutral-400">No paid tickets yet. <Link to="/book" className="text-gold underline">Book your ticket</Link></p>
            )}
            {list.map((b) => <Card key={b.reference} b={b} />)}
          </section>
        )}
      </main>
    </>
  )
}
