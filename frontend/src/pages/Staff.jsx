import { useEffect, useRef, useState } from 'react'
import QrScanner from 'qr-scanner'
import { Camera, CheckCircle2, LogOut, Minus, Plus, XCircle } from 'lucide-react'
import StaffLogin from '../components/StaffLogin'
import { staffApi, staffSession } from '../services/api'

// Gate scanner for staff. Camera needs HTTPS (the live site is). A manual code box is the fallback.
export default function Staff() {
  const [session, setSession] = useState(staffSession.get())
  const video = useRef(null)
  const scanner = useRef(null)
  const busy = useRef(false)
  const [result, setResult] = useState(null) // {code, info} | {error}
  const [count, setCount] = useState(1)
  const [done, setDone] = useState(null)
  const [manual, setManual] = useState('')
  const [camErr, setCamErr] = useState(null)

  const logout = () => { staffSession.clear(); setSession(null) }

  async function handle(code) {
    if (busy.current) return
    busy.current = true
    setDone(null)
    try {
      const info = await staffApi.lookup(code.trim())
      setCount(Math.max(info.remaining, 0) || 0)
      if (info.guests === 1 && info.remaining === 1) {  // single guest: admit in one step
        const r = await staffApi.checkIn(code.trim(), 1)
        setDone(r)
        return
      }
      setResult({ code: code.trim(), info })
    } catch (e) {
      if (e.status === 401) return logout()
      setResult({ error: e.status === 403 ? 'This account is not allowed to check in guests.' : e.message })
    }
  }

  useEffect(() => {
    if (!session || !video.current) return
    const s = new QrScanner(video.current, (r) => handle(r.data), { highlightScanRegion: true, preferredCamera: 'environment', maxScansPerSecond: 5 })
    scanner.current = s
    s.start().catch(() => setCamErr('Camera unavailable. Allow camera access, or type the code below.'))
    return () => s.destroy()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  const next = () => { setResult(null); setDone(null); busy.current = false }

  async function admit() {
    try {
      const r = await staffApi.checkIn(result.code, count)
      setDone(r)
      setResult(null)
    } catch (e) {
      setResult({ error: e.message })
    }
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
              <button className="btn btn-gold mt-4 w-full" onClick={admit}>Mark {count} as arrived</button>
            </>
          ) : (
            <p className="mt-4 flex items-center gap-2 text-red-300"><XCircle />Everyone on this ticket has already entered{info.last_checkin_at && ` (${new Date(info.last_checkin_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })})`}.</p>
          )}
          <button className="btn btn-line mt-3 w-full !min-h-[40px]" onClick={next}>Cancel / scan next</button>
        </section>
      )}

      {result?.error && (
        <section className="mt-4 border border-red-400/50 bg-red-950/30 p-5" role="alert">
          <p className="flex items-center gap-2 text-red-200"><XCircle />{result.error}</p>
          <button className="btn btn-line mt-3 w-full !min-h-[40px]" onClick={next}>Scan next</button>
        </section>
      )}

      {done && (
        <section className="mt-4 border border-green-500/50 bg-green-950/30 p-5" role="status">
          <p className="flex items-center gap-2 text-xl text-green-200"><CheckCircle2 />{done.just_admitted} admitted</p>
          <p className="mt-1 text-neutral-300">{done.holder} · {done.admitted} of {done.guests} in</p>
          <button className="btn btn-gold mt-3 w-full" onClick={next}>Scan next</button>
        </section>
      )}

      <form className="mt-6 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (manual) { handle(manual); setManual('') } }}>
        <input className="input" placeholder="Paste QR code text (backup)" value={manual} onChange={(e) => setManual(e.target.value)} />
        <button className="btn btn-line shrink-0 !px-4">Look up</button>
      </form>
    </main>
  )
}
