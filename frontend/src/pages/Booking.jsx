import { useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Minus, Plus } from 'lucide-react'
import Navbar from '../components/Navbar'
import { ErrorState, Loading } from '../components/Status'
import { useEvent } from '../hooks/useEvent'
import { useCustomer } from '../hooks/useCustomer'
import AccountStep from '../components/AccountStep'
import GoogleButton from '../components/GoogleButton'
import { api, myBookings } from '../services/api'
import { openCheckout } from '../services/razorpay'
import { inr, isPlaceholder } from '../lib'

const STEPS = ['Ticket', 'Quantity', 'Your details', 'Summary', 'Terms', 'Payment']
const PHONE = /^[6-9][0-9]{9}$/
const NAME = /^\p{L}[\p{L}\p{M} .'-]*$/u
const tenDigits = (v) => { const d = v.replace(/\D/g, ''); return d.length === 12 && d.startsWith('91') ? d.slice(2) : d.length === 11 && d.startsWith('0') ? d.slice(1) : d }
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function Booking() {
  const { event, loading, error, reload, preview } = useEvent()
  const acct = useCustomer()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const [ticketId, setTicketId] = useState(Number(params.get('ticket')) || null)
  const [qty, setQty] = useState(1)
  const [form, setForm] = useState({ name: '', phone: '', email: '' })
  const [touched, setTouched] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [booking, setBooking] = useState(null)
  const [idem, setIdem] = useState(() => crypto.randomUUID())

  const ticket = useMemo(() => event?.ticket_types.find((t) => t.id === ticketId), [event, ticketId])
  // DISPLAY-ONLY estimate. The server recalculates the real amount and Razorpay charges that.
  const est = useMemo(() => {
    if (!ticket) return null
    const sub = Number(ticket.price) * qty
    const tax = (sub * Number(event.tax_percent)) / 100
    const fee = (sub * Number(event.convenience_fee_percent)) / 100
    return { sub, tax, fee, total: sub + tax + fee }
  }, [ticket, qty, event])

  if (loading || !acct.config) return (<><Navbar /><Loading /></>)
  const useAccount = !!acct.customer            // signed in with Google
  const forced = acct.config.login_required     // organiser requires Google sign-in
  const googleOn = acct.config.google_enabled
  if (error) return (<><Navbar /><ErrorState message={error} onRetry={reload} /></>)

  const maxQty = ticket ? Math.min(ticket.max_per_booking, ticket.available) : 1
  const errs = {
    name: (form.name.trim().length < 2 || !NAME.test(form.name.trim())) && 'Enter your full name — letters only, at least 2 characters',
    phone: !PHONE.test(tenDigits(form.phone)) && 'Enter a valid 10-digit mobile number starting with 6–9',
    email: !EMAIL.test(form.email.trim()) && 'Enter a valid email address',
  }
  const detailsOk = useAccount ? (acct.config.phone_verification ? !!acct.customer?.phone_verified : !!acct.customer?.phone) : forced ? false : !errs.name && !errs.phone && !errs.email

  const next = () => {
    if (step === 2 && !detailsOk) return setTouched(true)
    setMsg(null)
    setStep((s) => s + 1)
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
        const body = useAccount ? { ticket_type: ticket.id, quantity: qty, accept_terms: accepted, name: form.name || acct.customer.name }
          : { ticket_type: ticket.id, quantity: qty, accept_terms: accepted, ...form, name: form.name.trim().replace(/\s+/g, ' '), phone: tenDigits(form.phone), email: form.email.trim() }
        b = await api.createBooking(body, idemRef)
        setBooking(b)
        myBookings.add(b.reference, b.access_token)
      }
      const r = await openCheckout({
        keyId: b.razorpay.key_id, orderId: b.razorpay.order_id, amountPaise: b.razorpay.amount_paise,
        name: event.name, description: `${qty} × ${ticket.name}`,
        prefill: useAccount ? { name: acct.customer.name, email: acct.customer.email, contact: acct.customer.phone } : { name: form.name, email: form.email, contact: form.phone },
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

          {step === 2 && useAccount && (
            <AccountStep clientId={acct.config.google_client_id} smsOn={acct.config.phone_verification} customer={acct.customer} onSignOut={acct.signOut} />
          )}

          {step === 2 && !useAccount && googleOn && (
            <div className="mb-6 space-y-3">
              <GoogleButton clientId={acct.config.google_client_id} />
              <p className="text-center text-xs text-neutral-500">Sign in to find your tickets on any phone{forced ? '' : ', or enter your details below'}.</p>
              {!forced && <div className="flex items-center gap-3 text-xs uppercase tracking-widest text-neutral-600"><span className="h-px flex-1 bg-white/10" />or<span className="h-px flex-1 bg-white/10" /></div>}
            </div>
          )}

          {step === 2 && !useAccount && !forced && (
            <form className="space-y-5" noValidate onSubmit={(e) => { e.preventDefault(); next() }}>
              {[['name', 'Full name', 'text', 'name'], ['phone', 'Mobile number', 'tel', 'tel'], ['email', 'Email address', 'email', 'email']].map(([k, label, type, ac]) => (
                <div key={k}>
                  <label htmlFor={k} className="mb-2 block text-sm text-neutral-400">{label}</label>
                  <input id={k} className="input" type={type} autoComplete={ac} inputMode={k === 'phone' ? 'numeric' : undefined} maxLength={k === 'phone' ? 15 : k === 'name' ? 60 : 100} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                    aria-invalid={touched && !!errs[k]} aria-describedby={`${k}-err`} />
                  {touched && errs[k] && <p id={`${k}-err`} className="mt-1 text-sm text-red-400">{errs[k]}</p>}
                </div>
              ))}
              <p className="text-sm text-neutral-500">Your ticket and booking confirmation will be tied to these details.</p>
            </form>
          )}

          {step === 3 && est && (
            <dl className="space-y-3 border border-white/15 p-6">
              <Row l={`${ticket.name} × ${qty}`} v={inr(est.sub)} />
              {est.tax > 0 && <Row l={`Taxes (${Number(event.tax_percent)}%)`} v={inr(est.tax)} />}
              {est.fee > 0 && <Row l="Convenience fee" v={inr(est.fee)} />}
              <div className="flex justify-between border-t border-white/15 pt-4 text-xl text-white"><dt>Total payable</dt><dd className="font-display text-gold">{inr(est.total)}</dd></div>
              <p className="text-xs text-neutral-500">The final amount is confirmed by our server when you proceed to payment.</p>
            </dl>
          )}

          {step === 4 && (
            <div>
              <div className="max-h-56 overflow-y-auto border border-white/15 p-4 text-sm text-neutral-400">
                <p className="mb-3 font-semibold text-white">All tickets are non-refundable.</p>
                <p className="whitespace-pre-line">{!event.terms_text || isPlaceholder(event.terms_text) ? 'Entry is by valid QR ticket only. Tickets are non-refundable. Open to couples and families. Alcohol is strictly prohibited. Full terms are on the Terms page.' : event.terms_text}</p>
                <p className="mt-3"><Link className="text-gold underline" to="/legal/terms" target="_blank">Full terms</Link></p>
              </div>
              <label className="mt-5 flex cursor-pointer items-start gap-3 text-neutral-200">
                <input type="checkbox" className="mt-1 h-5 w-5 accent-[#c9a45c]" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
                I have read and accept the event terms and conditions.
              </label>
            </div>
          )}

          {step === 5 && est && (
            <div className="space-y-4">
              <p className="text-neutral-300">{qty} × {ticket.name} for {useAccount ? acct.customer?.name || acct.customer?.email : form.name}. Total <strong className="text-gold">{inr(est.total)}</strong>.</p>
              <button className="btn btn-gold w-full" disabled={busy} onClick={pay}>{busy ? 'Please wait…' : booking ? 'Retry payment' : 'Pay securely with Razorpay'}</button>
              <p className="text-xs text-neutral-500">Your ticket is issued only after our server verifies the payment.</p>
            </div>
          )}
          {msg && <p role="alert" className="mt-5 border border-red-400/40 bg-red-950/30 p-4 text-sm text-red-200">{msg}</p>}
        </div>

        <div className="mt-10 flex items-center justify-between">
          {step > 0 && step < 5 || (step === 5 && !booking) ? <button className="flex items-center gap-2 text-neutral-400 hover:text-white" onClick={() => setStep(step - 1)}><ArrowLeft size={18} />Back</button> : <span />}
          {step < 5 && <button className="btn btn-gold" disabled={(step === 0 && !ticket) || (step === 2 && !detailsOk && (useAccount || forced)) || (step === 4 && !accepted)} onClick={next}>Continue</button>}
        </div>
      </main>
    </>
  )
}

const Row = ({ l, v }) => <div className="flex justify-between text-neutral-300"><dt>{l}</dt><dd>{v}</dd></div>

