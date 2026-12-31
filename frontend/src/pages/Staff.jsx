import { useEffect, useRef, useState } from 'react'
import QrScanner from 'qr-scanner'
import { Camera, CheckCircle2, LogOut, Minus, Plus, Search, XCircle } from 'lucide-react'
import StaffLogin from '../components/StaffLogin'
import { staffApi, staffSession } from '../services/api'

// Gate scanner for staff. Camera needs HTTPS (the live site is). Guests without a QR are found by search.
const TITLES = {
  cancelled: 'Booking cancelled', awaiting_confirmation: 'Payment not confirmed', unpaid: 'Not paid', expired: 'Booking expired',
  payment_failed: 'Payment failed', invalid_ticket: 'Not our ticket', payment_qr: 'Payment QR, not a ticket',
  not_found: 'Booking not found', already_checked_in: 'Already entered', entry_closed: 'Last entry time is over',
}
const clock = (t) => new Date(t).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
const looksLikeQr = (t) => t.length > 30 && t.includes(':')

export default function Staff() {
  const [session, setSession] = useState(staffSession.get())
  const video = useRef(null)
  const scanner = useRef(null)
  const busy = useRef(false)
  const [result, setResult] = useState(null) // {id, info, manual} | {error, title, booking}
  const [count, setCount] = useState(1)
  const [done, setDone] = useState(null)
  const [manual, setManual] = useState('')
  const [camErr, setCamErr] = useState(null)
  const [found, setFound] = useState(null) // {results, more, message}
  const [working, setWorking] = useState(false)

  const logout = () => { staffSession.clear(); setSession(null) }

  function refuse(e) {
    if (e.status === 401) return logout()
    if (e.status === 403) return setResult({ error: 'This account is not allowed to check in guests.' })
    setResult({ error: e.message, title: TITLES[e.code], booking: e.booking })
  }

  async function handle(text) {
    if (busy.current) return
    busy.current = true
    setDone(null)
    setFound(null)
    const id = { code: text.trim() }
    try {
      const info = await staffApi.lookup(id)
      setCount(info.remaining)
      if (info.guests === 1 && info.remaining === 1) {  // single guest: admit in one step
        setDone(await staffApi.checkIn(id, 1))
        return
      }
      setResult({ id, info })
    } catch (e) { refuse(e) }
  }

  // No QR: search, then staff pick the guest and confirm. Never admits in one step, because nothing was scanned.
  async function lookUp(e) {
    e.preventDefault()
    const q = manual.trim()
    if (!q || working) return
    next()
    if (looksLikeQr(q)) { setManual(''); handle(q); return }
    busy.current = true // a QR in view must not replace the search results
    setWorking(true)
    try { setFound(await staffApi.searchGuests(q)) } catch (err) { refuse(err) } finally { setWorking(false) }
  }

  function pick(b) {
    setFound(null)
    if (b.reason) return setResult({ error: b.reason, title: TITLES[b.reason_code], booking: { ...b, guests: b.quantity } })
    setCount(b.remaining)
    setResult({ id: { reference: b.reference }, info: b, manual: true })
  }

  useEffect(() => {
    if (!session || !video.current) return
    const s = new QrScanner(video.current, (r) => handle(r.data), { highlightScanRegion: true, preferredCamera: 'environment', maxScansPerSecond: 5 })
    scanner.current = s
    s.start().catch(() => setCamErr('Camera unavailable. Allow camera access, or type the code below.'))
    return () => s.destroy()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  const next = () => { setResult(null); setDone(null); setFound(null); busy.current = false }

  async function admit() {
    if (working) return // a double tap must not admit the group twice
    setWorking(true)
    try {
      const r = await staffApi.checkIn(result.id, count)
      setDone(r)
      setResult(null)
      setManual('')
    } catch (e) { refuse(e) } finally { setWorking(false) }
  }

  // Admin only: take back wrong entries, then show the booking again with the corrected count.
  async function undo(reference, n) {
    if (working || !window.confirm(`Undo entry for ${n} guest${n === 1 ? '' : 's'}? They can then be admitted again.`)) return
    setWorking(true)
    try {
      const info = await staffApi.bookingAction(reference, 'undo-entry', { count: n })
      setDone(null)
      setCount(info.remaining)
      setResult({ id: { reference }, info })
    } catch (e) { setDone(null); refuse(e) } finally { setWorking(false) }
  }

  if (!session) return <StaffLogin title="Gate check-in" onDone={setSession} />

  const info = result?.info
  return (
    <main className="mx-auto max-w-md px-4 pb-16 pt-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm text-neutral-400">
        <span>Gate check-in · {session.username}</span>
        <button onClick={logout} className="flex items-center gap-1 hover:text-white"><LogOut size={16} />Sign out</button>
      </div>
      <div className="relative overflow-hidden border border-white/15 bg-black">
        <video ref={video} className="aspect-square w-full object-cover" muted playsInline />
        {camErr && <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-neutral-300"><Camera className="mr-2" />{camErr}</p>}
      </div>

      {info && (
        <section className="mt-4 border border-gold/50 bg-coal p-5" aria-live="polite">
          <p className="text-xs uppercase tracking-widest text-neutral-500">{info.ticket_type} · {info.reference}</p>
          <p className="mt-1 break-words font-display text-3xl text-gold">{info.serials}</p>
          <p className="break-words text-xl text-white">{info.holder}</p>
          <p className="text-neutral-400">{info.phone}</p>
          {result.manual && info.remaining > 0 && <p className="mt-2 text-sm text-amber-300">No QR scanned. Ask the guest for the name and mobile number on this booking before you admit them.</p>}
          <p className="mt-2 text-neutral-300">{info.guests} guest{info.guests > 1 ? 's' : ''} · already in: {info.admitted} · left: <strong className="text-gold">{info.remaining}</strong></p>
          {info.remaining > 0 ? (
            <>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                <span className="text-neutral-400">Admit now</span>
                <div className="flex items-center gap-4">
                  <button className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" disabled={count <= 1} onClick={() => setCount(count - 1)} aria-label="Fewer"><Minus size={18} /></button>
                  <span className="w-10 text-center text-2xl tabular-nums text-white">{count}</span>
                  <button className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" disabled={count >= info.remaining} onClick={() => setCount(count + 1)} aria-label="More"><Plus size={18} /></button>
                </div>
              </div>
              <button className="btn btn-gold mt-4 w-full" disabled={working} onClick={admit}>{working ? 'Saving…' : `Mark ${count} as arrived`}</button>
            </>
          ) : (
            <p className="mt-4 flex items-center gap-2 text-red-300"><XCircle />Everyone on this ticket has already entered{info.last_checkin_at && ` at ${clock(info.last_checkin_at)}`}{info.last_checkin_by && `, scanned by ${info.last_checkin_by}`}.</p>
          )}
          {session.is_superuser && info.admitted > 0 && (
            <button className="btn btn-line mt-3 w-full !min-h-[40px]" disabled={working} onClick={() => undo(info.reference, 1)}>Undo 1 entry</button>
          )}
          <button className="btn btn-line mt-3 w-full !min-h-[40px]" onClick={next}>Cancel / scan next</button>
        </section>
      )}

      {result?.error && (
        <section className="mt-4 border border-red-400/50 bg-red-950/30 p-5" role="alert">
          <p className="flex items-center gap-2 text-xl text-red-200"><XCircle className="shrink-0" />{result.title || 'Cannot admit'}</p>
          <p className="mt-2 text-neutral-200">{result.error}</p>
          {result.booking && (
            <p className="mt-3 break-words text-sm text-neutral-400">{result.booking.holder} · {result.booking.phone}<br />{result.booking.reference} · {result.booking.guests} guest{result.booking.guests === 1 ? '' : 's'}</p>
          )}
          <button className="btn btn-line mt-3 w-full !min-h-[40px]" onClick={next}>Scan next</button>
        </section>
      )}

      {done && (
        <section className="mt-4 border border-green-500/50 bg-green-950/30 p-5" role="status">
          <p className="flex items-center gap-2 text-xl text-green-200"><CheckCircle2 />{done.just_admitted} admitted</p>
          <p className="mt-1 text-neutral-300">{done.holder} · {done.admitted} of {done.guests} in</p>
          <button className="btn btn-gold mt-3 w-full" onClick={next}>Scan next</button>
          {session.is_superuser && <button className="btn btn-line mt-3 w-full !min-h-[40px]" disabled={working} onClick={() => undo(done.reference, done.just_admitted)}>Undo this entry</button>}
        </section>
      )}

      <form className="mt-6" onSubmit={lookUp}>
        <label htmlFor="find" className="mb-1 block text-sm text-neutral-400">No QR? Find the guest</label>
        <div className="flex gap-2">
          <input id="find" className="input" placeholder="Serial, mobile or name" autoComplete="off" value={manual} onChange={(e) => setManual(e.target.value)} />
          <button className="btn btn-line shrink-0 !px-4" disabled={working} aria-label="Find guest"><Search size={18} /></button>
        </div>
      </form>

      {found && (
        <section className="mt-4" aria-live="polite">
          {found.message && <p className="text-amber-300">{found.message}</p>}
          <ul className="space-y-2">
            {found.results.map((b) => (
              <li key={b.reference}>
                <button className="w-full border border-white/15 bg-coal p-4 text-left hover:border-gold" onClick={() => pick(b)}>
                  <span className="block break-words text-lg text-white">{b.holder}</span>
                  <span className="block text-sm text-neutral-400">{b.phone} · {b.serials || b.reference}</span>
                  <span className={`mt-1 block text-sm ${b.reason || !b.remaining ? 'text-red-300' : 'text-green-300'}`}>
                    {b.reason ? TITLES[b.reason_code] : b.remaining ? `${b.remaining} of ${b.guests} still to enter` : 'Everyone has entered'}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {found.more && <p className="mt-2 text-sm text-neutral-400">More guests match. Type the full mobile number to narrow it down.</p>}
          <button className="btn btn-line mt-3 w-full !min-h-[40px]" onClick={next}>Back to scanning</button>
        </section>
      )}
    </main>
  )
}
