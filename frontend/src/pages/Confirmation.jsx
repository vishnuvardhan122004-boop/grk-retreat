import { useCallback, useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Clock, Download } from 'lucide-react'
import Navbar from '../components/Navbar'
import { ErrorState, Loading } from '../components/Status'
import { api } from '../services/api'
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
    if (b?.status !== 'pending') return
    const t = setInterval(load, 4000)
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
                <h1 className="mt-4 text-3xl text-white">{b.status === 'pending' ? 'Confirming your payment…' : b.status === 'refund_due' ? 'Payment received, but tickets could not be issued' : 'Booking not confirmed'}</h1>
                <p className="mt-2 text-neutral-400">
                  {b.status === 'pending' ? 'Waiting for the bank. This page updates automatically.' : b.status === 'refund_due' ? 'The event sold out while your payment was processing. You will be refunded; contact the organiser if needed.' : `Status: ${b.status}.`}
                </p>
              </div>
            )}
            <div className="mt-8 border border-white/15 p-6 text-neutral-300">
              <p>{b.quantity} × {b.ticket_type} · {b.event}</p>
              <p className="mt-1">Total paid: <span className="text-gold">{inr(b.total)}</span></p>
            </div>
            {b.tickets.map((t, i) => (
              <div key={t.ticket_id} className="mt-6 flex flex-col items-center gap-3 border border-gold/40 bg-coal p-6">
                <p className="text-sm uppercase tracking-widest text-neutral-500">Ticket {i + 1} of {b.tickets.length}</p>
                <img src={api.qrUrl(t)} alt={`QR code for ${t.ticket_id}`} className="h-56 w-56 bg-white p-2" />
                <p className="font-mono text-white">{t.ticket_id}</p>
                <a className="btn btn-line !min-h-[40px]" href={`${api.qrUrl(t)}&download=1`}><Download size={16} />Download</a>
              </div>
            ))}
            {b.status === 'paid' && <p className="mt-6 text-sm text-neutral-500">Save this page link - it is your access to these tickets. Show the QR code at the gate.</p>}
            <Link to="/" className="btn btn-line mt-8 w-full">Back to event</Link>
          </>
        )}
      </main>
    </>
  )
}
