import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Minus, Plus } from 'lucide-react'
import Navbar from '../components/Navbar'
import { ErrorState, Loading } from '../components/Status'
import { useEvent } from '../hooks/useEvent'
import AuthForm from '../components/AuthForm'
import { useGuest } from '../hooks/useGuest'
import { api, guestApi } from '../services/api'
import { openCheckout } from '../services/razorpay'
import { openCashfree } from '../services/cashfree'
import { inr, isPlaceholder } from '../lib'

const STEPS = ['Ticket', 'Quantity', 'Your account', 'Summary', 'Terms', 'Payment']

export default function Booking() {
  const { event, loading, error, reload, preview } = useEvent()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [ticketId, setTicketId] = useState(Number(params.get('ticket')) || null)
  const [qty, setQty] = useState(1)
  const guest = useGuest()
  const form = guest?.customer || { name: '', phone: '', email: '' }
  const [accepted, setAccepted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [booking, setBooking] = useState(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())
  const [utr, setUtr] = useState('')
  const [qrTick, setQrTick] = useState(0)
  useEffect(() => {
    if (!booking?.upi) return
    const t = setInterval(() => setQrTick((n) => n + 1), 5 * 60 * 1000) // reload the QR every 5 minutes
    return () => clearInterval(t)
  }, [booking?.upi])

  const ticket = useMemo(() => event?.ticket_types.find((t) => t.id === ticketId), [event, ticketId])
  // DISPLAY-ONLY estimate. The server recalculates the real amount and Razorpay charges that.
  const est = useMemo(() => {
    if (!ticket) return null
    const sub = Number(ticket.price) * qty
    const tax = (sub * Number(event.tax_percent)) / 100
    const fee = (sub * Number(event.convenience_fee_percent)) / 100
    return { sub, tax, fee, total: sub + tax + fee }
  }, [ticket, qty, event])

  if (loading) return (<><Navbar /><Loading /></>)
  if (error) return (<><Navbar /><ErrorState message={error} onRetry={reload} /></>)

  const maxQty = ticket ? Math.min(ticket.max_per_booking, ticket.available) : 1
  const next = () => {
    if (step === 2 && (!guest || guest.customer.must_change_password)) return
    setMsg(null)
    setStep((s) => s + 1)
  }

  async function sendUtr() {
    setBusy(true); setMsg(null)
    try {
      await api.submitUtr(booking.reference, { access_token: booking.access_token, utr })
      navigate(`/booking/${booking.reference}?token=${encodeURIComponent(booking.access_token)}`)
    } catch (e) { setMsg(e.message) } finally { setBusy(false) }
  }

  async function pay() {
    let idemRef = idem
    setBusy(true)
    setMsg(null)
    try {
      let b = booking
      if (b && new Date(b.expires_at) <= new Date()) {
        // The hold lapsed: never reuse the old order. Start a fresh booking (and fresh idempotency key).
        const fresh = crypto.randomUUID()
        setIdem(fresh); setBooking(null); b = null
        idemRef = fresh
      }
      if (!b) {
        const body = { ticket_type: ticket.id, quantity: qty, accept_terms: accepted }
        b = await api.createBooking(body, idemRef)
        setBooking(b)
      }
      if (b.upi) return // UPI mode: the guest now pays and sends the transaction ID below
      if (b.cashfree) { // Cashfree hosted checkout; it sends the guest back to the ticket page
        await openCashfree(b.cashfree.payment_session_id, b.cashfree.mode)
        return
      }
      if (b.payment_url) { // hosted Razorpay payment page; it sends the guest back to the ticket page
        window.location.href = b.payment_url
        return
      }
      const r = await openCheckout({
        keyId: b.razorpay.key_id, orderId: b.razorpay.order_id, amountPaise: b.razorpay.amount_paise,
        name: event.name, description: `${qty} × ${ticket.name}`,
        prefill: { name: form.name, email: form.email, contact: form.phone },
      })
      // Only the backend can confirm payment. We send the proof and wait for its verdict.
      try {
        await api.verifyPayment(b.reference, { access_token: b.access_token, ...r })
      } catch (ve) {
        // Money may have left the account even if this call failed (flaky network). The ticket page asks the
        // server to re-check with Razorpay, so go there unless the server explicitly rejected the signature.
        if (ve.code === 'bad_signature') throw ve
      }
      navigate(`/booking/${b.reference}?token=${encodeURIComponent(b.access_token)}`)
    } catch (e) {
      if (e.message === 'dismissed') setMsg('Payment window closed. Your tickets are held for a few minutes - you can try again.')
      else setMsg(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-2xl px-5 pb-24 pt-28">
        {preview && <p className="mb-4 bg-gold px-3 py-1 text-xs font-semibold text-ink">PREVIEW – mock data, payments need the backend.</p>}
        <ol className="mb-8 flex gap-1" aria-label="Progress">
          {STEPS.map((s, i) => <li key={s} className={`h-1 flex-1 ${i <= step ? 'bg-gold' : 'bg-white/15'}`} title={s} />)}
        </ol>
        <p className="eyebrow">Step {step + 1} of {STEPS.length}</p>
        <h1 className="mt-2 text-3xl text-white sm:text-4xl">{STEPS[step]}</h1>

        <div className="mt-8">
          {step === 0 && (
            <div className="space-y-3">
              {event.ticket_types.length === 0 && <p className="text-neutral-400">No tickets are on sale yet.</p>}
              {event.ticket_types.map((t) => {
                const off = !t.on_sale || t.available <= 0
                return (
                  <button key={t.id} disabled={off} onClick={() => { setTicketId(t.id); setQty(1) }} aria-pressed={ticketId === t.id}
                    className={`flex w-full items-center justify-between border p-5 text-left transition disabled:opacity-40 ${ticketId === t.id ? 'border-gold bg-coal' : 'border-white/15 hover:border-white/40'}`}>
                    <span><span className="block text-xl text-white">{t.name}</span><span className="text-sm text-neutral-500">{off ? 'Unavailable' : `${t.available} available`}</span></span>
                    <span className="font-display text-2xl text-gold">{inr(t.price)}</span>
                  </button>
                )
              })}
            </div>
          )}

          {step === 1 && ticket && (
            <div className="flex items-center justify-between border border-white/15 p-6">
              <div><p className="text-xl text-white">{ticket.name}</p><p className="text-sm text-neutral-500">Max {maxQty} per booking</p></div>
              <div className="flex items-center gap-4">
                <button className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" aria-label="Decrease" disabled={qty <= ticket.min_per_booking} onClick={() => setQty(qty - 1)}><Minus size={18} /></button>
                <span className="w-8 text-center text-2xl tabular-nums text-white" aria-live="polite">{qty}</span>
                <button className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" aria-label="Increase" disabled={qty >= maxQty} onClick={() => setQty(qty + 1)}><Plus size={18} /></button>
              </div>
            </div>
          )}

          {step === 2 && (guest ? (
            <div className="space-y-4 border border-white/15 p-6">
              <p className="text-neutral-300">Booking as <strong className="text-white">{form.name}</strong></p>
              <p className="text-sm text-neutral-400">{form.phone} · {form.email}</p>
              <p className="text-sm text-neutral-500">Your tickets are saved to this account. Find them anytime under My tickets.</p>
              {guest.customer.must_change_password && <p className="text-sm text-amber-300">You are using a temporary password. <Link to="/my-tickets" className="underline">Set your own password</Link> before booking.</p>}
              <button className="text-sm text-gold underline" onClick={() => guestApi.logout()}>Not you? Log out</button>
            </div>
          ) : (
            <div>
              <p className="mb-4 text-sm text-neutral-400">Log in or create a free account to book. Your tickets will be saved to it.</p>
              <AuthForm onDone={() => setStep(3)} />
            </div>
          ))}

          {step === 3 && est && (
            <dl className="space-y-3 border border-white/15 p-6">
              <Row l={`${ticket.name} × ${qty}`} v={inr(est.sub)} />
              {est.tax > 0 && <Row l={'Additional charges'} v={inr(est.tax)} />}
              {est.fee > 0 && <Row l="Convenience fee" v={inr(est.fee)} />}
              <div className="flex justify-between border-t border-white/15 pt-4 text-xl text-white"><dt>Total payable</dt><dd className="font-display text-gold">{inr(est.total)}</dd></div>
              <p className="text-xs text-neutral-500">The final amount is confirmed by our server when you proceed to payment.</p>
            </dl>
          )}

          {step === 4 && (
            <div>
              <div className="max-h-56 overflow-y-auto border border-white/15 p-4 text-sm text-neutral-400">
                <p className="mb-3 font-semibold text-white">All tickets are non-refundable.</p>
                <p className="whitespace-pre-line">{!event.terms_text || isPlaceholder(event.terms_text) ? 'Entry is by valid QR ticket only. Tickets are non-refundable. Open to couples and families. No alcohol entry or consumption. CCTV, security and bouncers on site. Full terms are on the Terms page.' : event.terms_text}</p>
                <p className="mt-3"><Link className="text-gold underline" to="/legal/terms" target="_blank">Full terms</Link></p>
              </div>
              <label className="mt-5 flex cursor-pointer items-start gap-3 text-neutral-200">
                <input type="checkbox" className="mt-1 h-5 w-5 accent-[#c9a45c]" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
                I have read and accept the event terms and conditions.
              </label>
            </div>
          )}

          {step === 5 && est && booking?.upi && (
            <div className="space-y-4">
              <p className="text-neutral-300">Pay <strong className="text-gold">{inr(booking.amount)}</strong> with any UPI app, then enter the 12-digit transaction ID (UTR) below.</p>
              <div className="flex flex-col items-center gap-3 border border-gold/40 bg-coal p-5">
                <img src={`${booking.upi.qr_url}&t=${qrTick}`} alt="UPI QR code to pay" className="h-56 w-56 bg-white p-2" />
                <p className="text-sm text-neutral-400">UPI ID: <span className="font-mono text-white">{booking.upi.upi_id}</span></p>
                <a href={booking.upi.link} className="btn btn-line !min-h-[40px]">Open my UPI app</a>
              </div>
              <label className="block text-sm text-neutral-300">UPI transaction ID (UTR, 12 digits) - optional, but it speeds up confirmation
                <input className="input mt-1" inputMode="numeric" maxLength={12} value={utr} onChange={(e) => setUtr(e.target.value.replace(/\D/g, ''))} placeholder="e.g. 412345678901" />
              </label>
              <button className="btn btn-gold w-full" disabled={busy || (utr.length > 0 && utr.length !== 12)} onClick={sendUtr}>{busy ? 'Please wait…' : 'I have paid'}</button>
              <p className="text-xs text-neutral-500">Your seats are held. Your ticket is issued once the organiser confirms the payment in their bank.</p>
            </div>
          )}
          {step === 5 && est && !booking?.upi && (
            <div className="space-y-4">
              <p className="text-neutral-300">{qty} × {ticket.name} for {form.name}. Total <strong className="text-gold">{inr(est.total)}</strong>.</p>
              <button className="btn btn-gold w-full" disabled={busy} onClick={pay}>{busy ? 'Please wait…' : booking ? 'Retry payment' : 'Continue to payment'}</button>
              <p className="text-xs text-neutral-500">Your ticket is issued only after our server verifies the payment.</p>
            </div>
          )}
          {msg && <p role="alert" className="mt-5 border border-red-400/40 bg-red-950/30 p-4 text-sm text-red-200">{msg}</p>}
        </div>

        <div className="mt-10 flex items-center justify-between">
          {step > 0 && step < 5 || (step === 5 && !booking) ? <button className="flex items-center gap-2 text-neutral-400 hover:text-white" onClick={() => setStep(step - 1)}><ArrowLeft size={18} />Back</button> : <span />}
          {step < 5 && <button className="btn btn-gold" disabled={(step === 0 && !ticket) || (step === 2 && (!guest || guest.customer.must_change_password)) || (step === 4 && !accepted)} onClick={next}>Continue</button>}
        </div>
      </main>
    </>
  )
}

const Row = ({ l, v }) => <div className="flex justify-between text-neutral-300"><dt>{l}</dt><dd>{v}</dd></div>

