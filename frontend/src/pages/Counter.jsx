import { useCallback, useEffect, useState } from 'react'
import { Banknote, CheckCircle2, LogOut, Minus, Plus, Smartphone } from 'lucide-react'
import StaffLogin from '../components/StaffLogin'
import { staffApi, staffSession } from '../services/api'
import { inr } from '../lib'

// Counter page for people selling tickets in person. Payment is taken by hand (cash or UPI) and recorded here.
export default function Counter() {
  const [session, setSession] = useState(staffSession.get())
  const [info, setInfo] = useState(null)
  const [sales, setSales] = useState([])
  const [f, setF] = useState({ ticket_type: '', quantity: 1, name: '', phone: '', payment_method: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [sold, setSold] = useState(null)

  const logout = () => { staffSession.clear(); setSession(null) }
  const load = useCallback(async () => {
    try {
      const i = await staffApi.counterInfo()
      setInfo(i)
      setF((x) => ({ ...x, ticket_type: x.ticket_type || i.ticket_types[0]?.id || '' }))
      setSales(await staffApi.counterSales())
    } catch (e) { if (e.status === 401) logout(); else setErr(e.message) }
  }, [])
  useEffect(() => { if (session) load() }, [session, load])

  if (!session) return <StaffLogin title="Counter sales" onDone={setSession} />

  const tt = info?.ticket_types.find((t) => String(t.id) === String(f.ticket_type))
  const total = tt ? Number(tt.price) * f.quantity : 0
  const ready = tt && f.name.trim().length >= 2 && f.payment_method && f.quantity >= 1 && f.quantity <= tt.available

  async function submit(e) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try {
      const b = await staffApi.sell({ ...f, ticket_type: Number(f.ticket_type) })
      setSold(b)
      setF({ ...f, quantity: 1, name: '', phone: '', payment_method: '' })
      load()
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }

  if (sold) {
    const link = `${window.location.origin}/booking/${sold.reference}?token=${sold.access_token}`
    const wa = `https://wa.me/${sold.phone ? '91' + sold.phone : ''}?text=${encodeURIComponent(`Your GRK Retreat tickets ${sold.serials}: ${link}`)}`
    return (
      <main className="mx-auto max-w-md px-4 pb-16 pt-6 text-center">
        <CheckCircle2 className="mx-auto text-green-400" size={44} />
        <h1 className="mt-2 text-xl text-white sm:text-2xl">Ticket issued · paid by {sold.payment_method.toUpperCase()}</h1>
        <p className="mt-1 font-display text-3xl text-gold">{sold.serials}</p>
        <p className="text-neutral-300">{sold.customer_name} · {sold.quantity} guest{sold.quantity > 1 ? 's' : ''} · {inr(sold.total)}</p>
        <img src={sold.qr_url} alt="Ticket QR code" className="mx-auto mt-4 w-64 max-w-full bg-white p-2" />
        <p className="mt-2 text-xs text-neutral-500">Show this QR to the buyer (they can screenshot it). It scans at the gate like any online ticket.</p>
        <a className="btn btn-line mt-4 w-full" href={wa} target="_blank" rel="noreferrer">Send on WhatsApp</a>
        <a className="btn btn-line mt-3 w-full" href={link} target="_blank" rel="noreferrer">Open ticket page</a>
        <button className="btn btn-gold mt-3 w-full" onClick={() => setSold(null)}>Sell another</button>
      </main>
    )
  }

  const methods = [['cash', 'Cash', Banknote], ['upi', 'UPI', Smartphone]]
  return (
    <main className="mx-auto max-w-md px-4 pb-16 pt-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm text-neutral-400">
        <span>Counter sales · {session.username}</span>
        <button onClick={logout} className="flex items-center gap-1 hover:text-white"><LogOut size={16} />Sign out</button>
      </div>
      {info && info.ticket_types.length === 0 && <p className="text-neutral-400">No tickets are on sale.</p>}
      {info && tt && (
        <form onSubmit={submit} className="space-y-4">
          {info.ticket_types.length > 1 && (
            <select className="input" value={f.ticket_type} onChange={(e) => setF({ ...f, ticket_type: e.target.value, quantity: 1 })} aria-label="Ticket type">
              {info.ticket_types.map((t) => <option key={t.id} value={t.id}>{t.name} · {inr(t.price)}</option>)}
            </select>
          )}
          <p className="text-sm text-neutral-400">{tt.name} · {inr(tt.price)} each · <strong className={tt.available ? 'text-gold' : 'text-red-300'}>{tt.available}</strong> counter ticket{tt.available === 1 ? '' : 's'} left of {tt.total}</p>
          {tt.available === 0 && (
            <div role="alert" className="border border-red-400/40 bg-red-500/10 p-3 text-sm text-red-200">
              {tt.total === 0
                ? <>Counter sales are switched off because the counter stock is 0. An admin must open <span className="text-gold">/console</span> → Edit site → Tickets, prices &amp; stock and set <strong>Offline tickets (counter, cash/UPI)</strong> to how many tickets the counter may sell, then tap Refresh here.</>
                : <>All {tt.total} counter tickets are sold. An admin can raise <strong>Offline tickets (counter, cash/UPI)</strong> in <span className="text-gold">/console</span> → Edit site → Tickets, prices &amp; stock, then tap Refresh here.</>}
              <button type="button" onClick={load} className="mt-2 block underline">Refresh</button>
            </div>
          )}
          <div className="flex items-center justify-between">
            <span className="text-neutral-300">Guests</span>
            <div className="flex items-center gap-4">
              <button type="button" className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" disabled={f.quantity <= 1} onClick={() => setF({ ...f, quantity: f.quantity - 1 })} aria-label="Fewer"><Minus size={18} /></button>
              <span className="w-10 text-center text-2xl tabular-nums text-white">{f.quantity}</span>
              <button type="button" className="flex h-12 w-12 items-center justify-center border border-white/30 disabled:opacity-30" disabled={f.quantity >= tt.available} onClick={() => setF({ ...f, quantity: f.quantity + 1 })} aria-label="More"><Plus size={18} /></button>
            </div>
          </div>
          <input className="input" placeholder="Buyer name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input className="input" inputMode="numeric" placeholder="Mobile number (optional)" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          <fieldset>
            <legend className="mb-2 text-sm text-neutral-300">Payment received as</legend>
            <div className="grid grid-cols-2 gap-3">
              {methods.map(([v, l, Icon]) => (
                <button type="button" key={v} aria-pressed={f.payment_method === v} onClick={() => setF({ ...f, payment_method: v })}
                  className={`flex min-h-[64px] items-center justify-center gap-2 border text-lg ${f.payment_method === v ? 'border-gold bg-gold/15 text-gold' : 'border-white/20 text-neutral-300'}`}><Icon size={20} />{l}</button>
              ))}
            </div>
          </fieldset>
          {err && <p role="alert" className="text-sm text-red-400">{err}</p>}
          <button className="btn btn-gold w-full" disabled={!ready || busy}>{busy ? 'Issuing…' : `Collect ${inr(total)} and issue ticket`}</button>
        </form>
      )}
      {!info && err && <p className="text-red-300">{err}</p>}
      {info && (
        <section className="mt-8">
          <h2 className="text-lg text-white">Your sales today</h2>
          <p className="mt-1 text-sm text-neutral-300">
            Cash: {info.today.cash?.tickets || 0} tickets · {inr(info.today.cash?.amount || 0)} &nbsp;|&nbsp; UPI: {info.today.upi?.tickets || 0} tickets · {inr(info.today.upi?.amount || 0)}
          </p>
          <ul className="mt-3 divide-y divide-white/10 text-sm">
            {sales.slice(0, 15).map((s) => (
              <li key={s.reference} className="flex flex-wrap justify-between gap-x-3 py-2"><span className="min-w-0 break-words"><span className="font-mono text-gold">{s.serials}</span> {s.name}</span><span className="text-neutral-400">{s.payment_method.toUpperCase()} · {inr(s.total)}</span></li>
            ))}
          </ul>
        </section>
      )}
    </main>
  )
}
