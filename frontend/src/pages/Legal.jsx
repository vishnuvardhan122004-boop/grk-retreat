import { Link, useParams } from 'react-router-dom'
import Navbar from '../components/Navbar'
import Footer from '../components/Footer'
import { ErrorState, Loading } from '../components/Status'
import { useEvent } from '../hooks/useEvent'
import { isPlaceholder } from '../lib'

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
Payments are processed by Razorpay. We never store your card details; Razorpay payment records we receive may include limited payment details such as your UPI ID.
We do not sell your data. Contact the organiser to ask for your details to be corrected or removed.`,
}
const kinds = { terms: ['Terms & conditions', 'terms_text'], privacy: ['Privacy policy', 'privacy_text'] }

export default function Legal({ notFound }) {
  const { kind } = useParams()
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
            {kind === 'terms' && <p className="mt-6 border border-gold/40 bg-coal p-4 text-white">All tickets are non-refundable.</p>}
            <div className="mt-8 whitespace-pre-line text-neutral-300">
              {!event[meta[1]] || isPlaceholder(event[meta[1]]) ? DEFAULTS[meta[1]] : event[meta[1]]}
            </div>
          </>
        )}
      </main>
      {event && <Footer event={event} />}
    </>
  )
}
