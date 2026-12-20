import { useCallback, useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Clock } from 'lucide-react'
import Navbar from '../components/Navbar'
import { ErrorState, Loading } from '../components/Status'
import { api } from '../services/api'
import TicketActions from '../components/TicketActions'
import { inr } from '../lib'

export default function Confirmation() {
  const { reference } = useParams()
  const token = useSearchParams()[0].get('token')
  const [b, setB] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(() => api.getBooking(reference, token).then(setB).catch((e) => setError(e.message)), [reference, token])
  useEffect(() => { load() }, [load])
  // Webhook may confirm slightly after the redirect: poll while pending.
  useEffect(() => {
    if (b?.status !== 'pending' || (!b.awaiting_confirmation && Date.now() - new Date(b.expires_at) > 10 * 60 * 1000)) return
    const t = setInterval(load, b.awaiting_confirmation ? 15000 : 4000)
    return () => clearInterval(t)
  }, [b?.status, load])

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-2xl px-5 pb-20 pt-28">
        {!b && !error && <Loading />}
        {error && <ErrorState message={error} />}
        {b && (
          <>
            {b.status === 'paid' ? (
              <div className="text-center">
                <CheckCircle2 className="mx-auto text-gold" size={56} />
                <h1 className="mt-4 text-4xl text-white">You're in!</h1>
                <p className="mt-2 text-neutral-400">Booking reference <strong className="text-white">{b.reference}</strong></p>
              </div>
            ) : (
              <div className="text-center">
                <Clock className="mx-auto text-gold" size={56} />
                <h1 className="mt-4 text-3xl text-white">{b.awaiting_confirmation ? 'Payment received, awaiting confirmation' : b.status === 'pending' && new Date(b.expires_at) < new Date() ? 'We have not received your payment' : b.status === 'pending' ? 'Confirming your payment…' : 'Booking not confirmed'}</h1>
                <p className="mt-2 text-neutral-400">
                  {b.awaiting_confirmation ? `${b.upi_utr ? `Transaction ID ${b.upi_utr}. ` : ""}The organiser checks the payment in their bank and confirms your booking, usually within a few hours. Your seats are held and this page updates by itself. Booking ${b.reference}.` : b.status === 'pending' && new Date(b.expires_at) < new Date() ? 'If money was deducted, please contact the organiser with booking ' + b.reference + '. You can book again from the event page.' : b.status === 'pending' ? 'Waiting for the bank. This page updates automatically.' : `Status: ${b.status}.`}
                </p>
              </div>
            )}
            {b.awaiting_confirmation && (
              <p className="mt-6 border border-gold/40 bg-coal p-4 text-center text-neutral-200">
                For more, please contact: <a className="text-gold" href="tel:+919346105903">+91 93461 05903</a> and <a className="text-gold" href="tel:+919008655227">+91 9008655227</a>
              </p>
            )}
            <div className="mt-8 border border-white/15 p-6 text-neutral-300">
              <p>{b.quantity} × {b.ticket_type} · {b.event}</p>
              <p className="mt-1">Total: <span className="text-gold">{inr(b.total)}</span></p>
            </div>
            {b.status === 'paid' && (
              <div className="mt-6 flex flex-col items-center gap-3 border border-gold/40 bg-coal p-6">
                <p className="text-sm uppercase tracking-widest text-neutral-500">One entry pass for {b.quantity} {b.quantity > 1 ? 'guests' : 'guest'}</p>
                <img src={b.qr_url} alt={`Entry QR code for booking ${b.reference}`} className="h-60 w-60 bg-white p-2" />
                <p className="font-display text-4xl text-gold">{b.serials}</p>
                <p className="font-mono text-xs text-neutral-500">Booking {b.reference}</p>
                <TicketActions booking={b} />
                <ul className="mt-2 w-full divide-y divide-white/10 border-t border-white/10 text-sm">
                  {b.tickets.map((t) => (
                    <li key={t.ticket_id} className="flex justify-between py-2 text-neutral-300">
                      <span className="font-mono">{t.serial}</span>
                      <span className={t.status === 'checked_in' ? 'text-gold' : 'text-neutral-500'}>{t.status === 'checked_in' ? 'Entered' : 'Not entered yet'}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {b.status === 'paid' && <p className="mt-6 text-sm text-neutral-500">We also remember this booking on this phone. Open 'My tickets' from the menu any time, or look it up with your mobile number and email. Show this one QR code at the gate - everyone in your group can be admitted with it.</p>}
            <div className="mt-8 grid grid-cols-2 gap-3">
              <Link to="/my-tickets" className="btn btn-line !px-2 !text-xs">My tickets</Link>
              <Link to="/" className="btn btn-line !px-2 !text-xs">Back to event</Link>
            </div>
          </>
        )}
      </main>
    </>
  )
}
