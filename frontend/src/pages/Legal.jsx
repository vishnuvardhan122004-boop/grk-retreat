import { Link, useParams } from 'react-router-dom'
import Navbar from '../components/Navbar'
import Footer from '../components/Footer'
import { ErrorState, Loading } from '../components/Status'
import { useEvent } from '../hooks/useEvent'
import { inr, isPlaceholder } from '../lib'

const DEFAULTS = {
  terms_text: `1. Entry is by a valid QR ticket only. Each ticket admits one guest, and the QR can be scanned once per guest.
2. No alcohol. Bringing alcohol into the venue and consuming it on the premises are strictly prohibited. Anyone found with alcohol will be refused entry or asked to leave.
3. Your safety: the whole venue is under CCTV surveillance, with security staff and bouncers on duty throughout the event to protect families and women. Guests who misbehave, harass others or create trouble will be removed without refund.
4. The event is open to couples and families. Parents may bring children below the age of 5.
   There is no re-entry: once a guest leaves the venue they cannot come back in.
5. All tickets are non-refundable.
6. Fire camp and cracker show areas must be used only as directed by staff. Guests attend at their own risk and must follow staff instructions.
7. The organiser may change the programme for safety or weather reasons.`,
  privacy_text: `We collect your name, mobile number and email only to issue and verify your tickets and to contact you about the event.
Payments are processed securely by our payment gateway partner. We never store your card details; payment records we receive may include limited payment details such as your UPI ID.
We do not sell your data. Contact the organiser to ask for your details to be corrected or removed.`,
}
const REFUND = `All tickets are non-refundable and non-cancellable. Once a ticket is issued, we cannot cancel it or refund the amount, and we do not offer exchanges or transfers of tickets for other dates.

Failed or duplicate payments: if money is deducted from your account but no ticket is issued, or if you are charged twice for the same booking, the amount is returned automatically to the original payment method by the payment gateway, usually within 5 to 7 working days. If it does not arrive, contact us with your booking reference and payment details.

If the organiser cancels the event, we will announce the next steps on our website and contact guests on the mobile number used for booking.`
const kinds = {
  terms: ['Terms & conditions', 'terms_text'],
  privacy: ['Privacy policy', 'privacy_text'],
  refund: ['Refunds & Cancellations', 'refund_text'],
  contact: ['Contact us', 'contact'],
}

export default function Legal({ notFound, kind: kindProp }) {
  const params = useParams()
  const kind = kindProp || params.kind
  const { event, loading, error } = useEvent()
  const meta = kinds[kind]
  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-3xl px-5 pb-20 pt-32">
        {loading && <Loading />}
        {error && <ErrorState message={error} />}
        {(notFound || (event && !meta)) && (<><ErrorState message="Page not found." /><p className="mt-6 text-center"><Link to="/" className="text-gold hover:underline">Back to home</Link></p></>)}
        {event && meta && (
          <>
            <h1 className="text-4xl text-white">{meta[0]}</h1>
            {(kind === 'terms' || kind === 'refund') && <p className="mt-6 border border-gold/40 bg-coal p-4 text-white">All tickets are non-refundable and non-cancellable.</p>}
            {kind === 'contact' ? (
              <div className="mt-8 space-y-4 text-neutral-300">
                <p className="text-white">{event.organizer_name || 'GRK Retreat'}</p>
                <p>{event.venue_address && !isPlaceholder(event.venue_address) ? event.venue_address : 'GRK Retreat, Pulamathi, Hindupur, Andhra Pradesh 515201, India'}</p>
                {event.contact_phone && <p>Phone: <a className="text-gold hover:underline" href={`tel:${event.contact_phone.replace(/[^+\d]/g, '')}`}>{event.contact_phone}</a></p>}
                {event.contact_email && <p>Email: <a className="text-gold hover:underline" href={`mailto:${event.contact_email}`}>{event.contact_email}</a></p>}
                <p>Reach us for any question about your booking or payment. Please quote your booking reference.</p>
                <h2 className="pt-4 text-2xl text-white">Products and pricing</h2>
                {event.ticket_types.map((t) => <p key={t.id}>{t.name} - {inr(t.price)} per person (INR), entry to {event.name}.</p>)}
              </div>
            ) : (
              <div className="mt-8 whitespace-pre-line text-neutral-300">
                {meta[1] === 'refund_text' ? REFUND : !event[meta[1]] || isPlaceholder(event[meta[1]]) ? DEFAULTS[meta[1]] : event[meta[1]]}
              </div>
            )}
          </>
        )}
      </main>
      {event && <Footer event={event} />}
    </>
  )
}
