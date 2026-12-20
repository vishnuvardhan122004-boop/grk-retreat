import { useCallback, useEffect, useState } from 'react'
import { Bell, Download, LogOut, RefreshCw } from 'lucide-react'
import StaffLogin from '../components/StaffLogin'
import { staffApi, staffSession } from '../services/api'
import { inr } from '../lib'
import EditSite from '../components/EditSite'

const TABS = ['Overview', 'Bookings', 'Guests', 'Team', 'Activity', 'Edit site']
const ts = (v) => (v ? new Date(v).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '-')
const badge = { paid: 'text-green-300', pending: 'text-amber-300', expired: 'text-neutral-500', failed: 'text-red-300', cancelled: 'text-red-400' }

export default function AdminConsole() {
  const [session, setSession] = useState(staffSession.get())
  const [tab, setTab] = useState('Overview')
  const [filter, setFilter] = useState('')
  const go = (t, f = '') => { setFilter(f); setTab(t) }
  const logout = () => { staffSession.clear(); setSession(null) }
  if (!session) return <StaffLogin title="Admin console" onDone={setSession} />
  if (!session.is_superuser) return (
    <main className="mx-auto mt-24 max-w-sm px-5 text-center text-neutral-300">
      <p>This account can check in guests but cannot view the admin console.</p>
      <button className="btn btn-line mt-4" onClick={logout}>Sign out</button>
    </main>
  )
  return (
    <main className="mx-auto max-w-6xl px-3 pb-20 pt-4 sm:px-4 sm:pt-6">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl text-white sm:text-2xl">GRK Retreat · Admin</h1>
        <div className="flex items-center gap-4 text-sm text-neutral-400">
          <button onClick={logout} className="flex items-center gap-1 hover:text-white"><LogOut size={16} />Sign out</button>
        </div>
      </div>
      <AlertBar go={go} onAuthFail={logout} />
      <div className="-mx-3 mb-6 flex gap-1 overflow-x-auto border-b border-white/10 px-3 sm:mx-0 sm:px-0" role="tablist">
        {TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`min-h-[44px] shrink-0 whitespace-nowrap px-4 text-sm sm:px-5 ${tab === t ? 'border-b-2 border-gold text-gold' : 'text-neutral-400'}`}>{t}</button>)}
      </div>
      {tab === 'Overview' && <Overview onAuthFail={logout} />}
      {tab === 'Bookings' && <Bookings key={filter} initialStatus={filter} />}
      {tab === 'Guests' && <Guests />}
      {tab === 'Team' && <Team me={session.username} />}
      {tab === 'Activity' && <Activity />}
      {tab === 'Edit site' && <EditSite />}
    </main>
  )
}

// Things that need the organiser's attention, shown on every tab. Refreshes every minute.
function AlertBar({ go, onAuthFail }) {
  const [alerts, setAlerts] = useState(null)
  const [open, setOpen] = useState(true)
  const [all, setAll] = useState(false)
  useEffect(() => {
    let live = true
    const load = () => staffApi.dashboard().then((d) => live && setAlerts(d.alerts || [])).catch((e) => { if (e.status === 401) onAuthFail() })
    load()
    const t = setInterval(load, 60000)
    window.addEventListener('grk-admin-changed', load)  // refresh right after a confirm / cancel / edit
    return () => { live = false; clearInterval(t); window.removeEventListener('grk-admin-changed', load) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  if (!alerts || alerts.length === 0) return alerts ? <p className="mb-4 text-sm text-green-300">Nothing needs your attention right now.</p> : null
  const tone = { red: 'border-red-400/50 bg-red-950/30 text-red-100', amber: 'border-amber-400/40 bg-amber-950/20 text-amber-100', info: 'border-white/15 bg-coal text-neutral-300' }
  const urgent = alerts.filter((a) => a.level === 'red').length
  return (
    <section className="mb-5" aria-label="Alerts">
      <button className="mb-2 flex items-center gap-2 text-sm text-neutral-300" onClick={() => setOpen(!open)} aria-expanded={open}>
        <Bell size={16} className={urgent ? 'text-red-300' : 'text-amber-300'} />
        {alerts.length} alert{alerts.length === 1 ? '' : 's'}{urgent ? ` · ${urgent} urgent` : ''} <span className="text-neutral-500">({open ? 'hide' : 'show'})</span>
      </button>
      {open && (
        <ul className="space-y-2">
          {(all ? alerts : alerts.slice(0, 3)).map((a, i) => (
            <li key={i} className={`flex flex-wrap items-center justify-between gap-2 border p-3 text-sm ${tone[a.level] || tone.info}`}>
              <span>{a.text}</span>
              {a.tab && <button className="underline" onClick={() => go(a.tab, a.filter || '')}>Open {a.tab}</button>}
            </li>
          ))}
        </ul>
      )}
      {open && alerts.length > 3 && <button className="mt-2 text-sm text-neutral-400 underline" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${alerts.length}`}</button>}
    </section>
  )
}

function useLoad(fn, deps) {
  const [s, setS] = useState({ data: null, err: null, loading: true })
  const load = useCallback(() => {
    setS((x) => ({ ...x, loading: true, err: null }))
    fn().then((data) => setS({ data, err: null, loading: false })).catch((e) => setS({ data: null, err: e.message, loading: false }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(load, [load])
  return { ...s, reload: load }
}

const Stat = ({ l, v, sub }) => (
  <div className="min-w-0 border border-white/10 bg-coal p-4 sm:p-5"><p className="text-xs uppercase tracking-widest text-neutral-500">{l}</p><p className="mt-2 break-words font-display text-2xl text-white sm:text-3xl">{v}</p>{sub && <p className="mt-1 text-xs text-neutral-500">{sub}</p>}</div>
)
const State = ({ s }) => s.loading && !s.data ? <p className="text-neutral-400">Loading…</p> : s.err ? <p className="text-red-300">{s.err} <button className="underline" onClick={s.reload}>Retry</button></p> : null

function Overview() {
  const s = useLoad(() => staffApi.dashboard(), [])
  const d = s.data
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2 sm:gap-3">
        <button className="btn btn-line !min-h-[40px] !px-4 sm:!px-7" onClick={s.reload}><RefreshCw size={14} />Refresh</button>
        <button className="btn btn-line !min-h-[40px] !px-4 sm:!px-7" onClick={() => staffApi.csv()}><Download size={14} />Export CSV</button>
        <button className="btn btn-line !min-h-[40px] !px-4 sm:!px-7 !border-red-400/60 !text-red-300" onClick={async () => {
          if (!window.confirm('Delete EVERY booking and ticket so the event starts from zero? A backup CSV will download first. This cannot be undone.')) return
          if (window.prompt('Type DELETE ALL BOOKINGS to confirm') !== 'DELETE ALL BOOKINGS') return
          try { const n = await staffApi.clearBookings(); window.alert(`Deleted ${n} bookings. Your backup CSV was downloaded.`); s.reload() } catch (e) { window.alert(e.message) }
        }}>Clear all bookings</button>
      </div>
      <State s={s} />
      {d && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat l="Revenue" v={inr(d.revenue)} sub={`${d.paid_bookings} paid bookings`} />
            <Stat l="Total bookings" v={d.total_bookings} sub={d.bookings_by_status && `${d.bookings_by_status.pending} awaiting payment · ${d.bookings_by_status.expired + d.bookings_by_status.failed + d.bookings_by_status.cancelled} expired/cancelled`} />
            <Stat l="Guests checked in" v={`${d.checkins.checked_in} / ${d.checkins.issued}`} />
            <Stat l="Pending UPI confirms" v={d.pending_confirmations ?? 0} />
          </div>
          <h2 className="mb-3 mt-8 text-xl text-white">Guests at a glance</h2>
          <BarChart bars={[
            { l: 'Registered guests', v: d.registered_guests },
            { l: 'Tickets booked (paid)', v: d.tickets_booked },
            { l: 'Tickets issued', v: d.checkins.issued },
            { l: 'Tickets scanned at gate', v: d.checkins.checked_in },
          ]} />
          <h2 className="mb-3 mt-8 text-xl text-white">Inventory</h2>
          <Table head={['Ticket', 'Online left / total', 'Counter left / total']} rows={d.inventory.map((i) => [i.ticket_type, `${i.available} / ${i.total}`, `${i.offline_available} / ${i.offline_total}`])} />
          <h2 className="mb-3 mt-8 text-xl text-white">Sales by payment type</h2>
          <Table head={['Channel', 'Payment', 'Tickets', 'Revenue']} rows={(d.by_channel || []).map((c) => [c.channel, c.payment_method.toUpperCase(), c.tickets, inr(c.revenue)])} empty="No paid bookings yet." />
          <h2 className="mb-3 mt-8 text-xl text-white">Sales by category</h2>
          <Table head={['Ticket', 'Tickets sold', 'Revenue']} rows={d.sales_by_category.map((c) => [c.ticket_type__name, c.tickets, inr(c.revenue)])} empty="No paid bookings yet." />
        </>
      )}
    </>
  )
}

function BarChart({ bars }) {
  const max = Math.max(1, ...bars.map((b) => b.v))
  return (
    <div className="space-y-3 border border-white/10 bg-coal p-4 sm:p-5">
      {bars.map((b) => (
        <div key={b.l}>
          <div className="mb-1 flex justify-between gap-3 text-sm text-neutral-300"><span>{b.l}</span><span className="text-white">{b.v}</span></div>
          <div className="h-5 bg-white/5"><div className="h-5 bg-gold" style={{ width: `${(b.v / max) * 100}%`, minWidth: b.v ? 4 : 0 }} /></div>
        </div>
      ))}
    </div>
  )
}

// Wide screens get a table. Phones get one card per row, each value labelled with its column name.
function Table({ head, rows, empty = 'Nothing yet.' }) {
  return (
    <>
      <div className="hidden overflow-x-auto border border-white/10 md:block">
        <table className="w-full min-w-[480px] text-left text-sm">
          <thead className="bg-coal text-xs uppercase tracking-wider text-neutral-500"><tr>{head.map((h, hi) => <th key={hi} className="px-4 py-3 font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-white/5">
            {rows.length === 0 ? <tr><td className="px-4 py-6 text-neutral-500" colSpan={head.length}>{empty}</td></tr>
              : rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-4 py-3 text-neutral-300">{c}</td>)}</tr>)}
          </tbody>
        </table>
      </div>
      <div className="space-y-3 md:hidden">
        {rows.length === 0 ? <p className="border border-white/10 px-4 py-6 text-sm text-neutral-500">{empty}</p>
          : rows.map((r, i) => (
            <dl key={i} className="divide-y divide-white/5 border border-white/10 bg-coal/40 text-sm">
              {r.map((c, j) => (c === '' || c === null || c === undefined) ? null : typeof head[j] === 'string' ? (
                <div key={j} className="flex items-start justify-between gap-4 px-4 py-2.5">
                  <dt className="shrink-0 text-xs uppercase tracking-wider text-neutral-500">{head[j]}</dt>
                  <dd className="min-w-0 break-words text-right text-neutral-300">{c}</dd>
                </div>
              ) : (
                <div key={j} className="flex items-center gap-3 px-4 py-2.5 text-xs text-neutral-500"><span className="[&>input]:h-5 [&>input]:w-5">{c}</span>Select</div>
              ))}
            </dl>
          ))}
      </div>
    </>
  )
}

function Bookings({ initialStatus = '' }) {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState(initialStatus)
  const [page, setPage] = useState(1)
  const [term, setTerm] = useState('')
  useEffect(() => { const t = setTimeout(() => { setTerm(q); setPage(1) }, 350); return () => clearTimeout(t) }, [q])
  const s = useLoad(() => staffApi.bookings({ q: term, status, page }), [term, status, page])
  const d = s.data
  const [sel, setSel] = useState([])
  const [bulkBusy, setBulkBusy] = useState(false)
  useEffect(() => { setSel([]) }, [term, status, page])
  const cancellable = (d?.results || []).filter((b) => b.status !== 'cancelled')
  const toggle = (ref) => setSel((x) => (x.includes(ref) ? x.filter((r) => r !== ref) : [...x, ref]))
  const bulkCancel = async () => {
    if (!window.confirm(`Cancel ${sel.length} selected booking(s)? QR codes stop working and seats go back on sale.`)) return
    setBulkBusy(true)
    const failed = []
    for (const ref of sel) {
      try { await staffApi.bookingAction(ref, 'cancel') } catch (e) { failed.push(`${ref}: ${e.message}`) }
    }
    setBulkBusy(false); setSel([])
    if (failed.length) window.alert(`Could not cancel:\n${failed.join('\n')}`)
    s.reload()
  }
  return (
    <>
      {sel.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border border-red-400/40 bg-red-950/30 p-3 text-sm">
          <span>{sel.length} selected</span>
          <span className="flex gap-3">
            <button className="underline" onClick={() => setSel([])}>Clear</button>
            <button disabled={bulkBusy} className="btn btn-line !min-h-[36px] !px-4 text-red-300" onClick={bulkCancel}>{bulkBusy ? 'Cancelling…' : 'Cancel selected'}</button>
          </span>
        </div>
      )}
      <div className="mb-4 flex flex-col gap-3 sm:flex-row">
        <input className="input" placeholder="Search name, phone, email, reference or serial (e.g. A004712)" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input sm:w-48" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} aria-label="Status filter">
          <option value="">All statuses</option>
          {['paid', 'pending', 'expired', 'failed', 'cancelled'].map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
      </div>
      <State s={s} />
      {d && (
        <>
          <Table head={[<input type="checkbox" aria-label="Select all" checked={cancellable.length > 0 && sel.length === cancellable.length} onChange={(e) => setSel(e.target.checked ? cancellable.map((b) => b.reference) : [])} />, 'Serials', 'Reference', 'Guest', 'Phone', 'Ticket', 'Total', 'Paid via', 'Status', 'In', 'Booked', 'Actions']}
            rows={d.results.map((b) => [b.status === 'cancelled' ? '' : <input type="checkbox" aria-label={`Select ${b.reference}`} checked={sel.includes(b.reference)} onChange={() => toggle(b.reference)} />, <span className="font-mono text-gold">{b.serials || '-'}</span>, <span className="font-mono">{b.reference}</span>, <>{b.name}<br /><span className="text-xs text-neutral-500">{b.email}</span></>, b.phone, `${b.quantity} × ${b.ticket_type}`, inr(b.total), b.channel === 'offline' ? `Counter · ${b.payment_method.toUpperCase()}` : 'Online', <><span className={badge[b.status]}>{b.status}</span>{b.claimed_paid && b.status === 'pending' && <><br /><span className="font-mono text-xs text-amber-300">{b.utr ? `UTR ${b.utr}` : `Says paid, no UTR (note ${b.reference})`}</span></>}</>, `${b.admitted}/${b.guests}`, ts(b.created_at), <Actions b={b} onDone={s.reload} />])}
            empty="No bookings match." />
          <div className="mt-4 flex items-center justify-between text-sm text-neutral-400">
            <span>{d.count} booking{d.count === 1 ? '' : 's'}</span>
            <span className="flex gap-2">
              <button className="btn btn-line !min-h-[36px] !px-4" disabled={page <= 1} onClick={() => setPage(page - 1)}>Prev</button>
              <button className="btn btn-line !min-h-[36px] !px-4" disabled={page * d.page_size >= d.count} onClick={() => setPage(page + 1)}>Next</button>
            </span>
          </div>
        </>
      )}
    </>
  )
}

function Actions({ b, onDone }) {
  const [busy, setBusy] = useState(false)
  const run = async (action) => {
    const msg = action === 'confirm'
      ? `Confirm booking ${b.reference} and issue ${b.quantity} ticket(s) for ${b.name}? Only do this if the money was received.`
      : `Cancel booking ${b.reference} (${b.name}, ${b.quantity} ticket(s))? The QR stops working and the seats go back on sale.`
    if (!window.confirm(msg)) return
    setBusy(true)
    try { await staffApi.bookingAction(b.reference, action); onDone && onDone() }
    catch (e) { window.alert(e.message || 'Failed') }
    setBusy(false)
  }
  return (
    <span className="flex justify-end gap-4 whitespace-nowrap">
      {b.status !== 'paid' && b.status !== 'cancelled' && <button disabled={busy} className="text-emerald-400 underline" onClick={() => run('confirm')}>Confirm</button>}
      {b.status !== 'cancelled' && <button disabled={busy} className="text-red-400 underline" onClick={() => run('cancel')}>Cancel</button>}
    </span>
  )
}

function Activity() {
  const [f, setF] = useState('')
  const s = useLoad(() => staffApi.activity(f), [f])
  return (
    <>
      <div className="mb-4 flex flex-wrap gap-3">
        <select className="input flex-1 sm:w-56 sm:flex-none" value={f} onChange={(e) => setF(e.target.value)} aria-label="Activity filter">
          <option value="">Everything</option>
          {[['booking', 'Bookings'], ['payment', 'Payments'], ['webhook', 'Webhooks'], ['checkin', 'Check-ins'], ['auth', 'Logins'], ['export', 'Exports']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <button className="btn btn-line !min-h-[40px]" onClick={s.reload}><RefreshCw size={14} />Refresh</button>
      </div>
      <State s={s} />
      {s.data && <Table head={['When', 'Action', 'Who', 'Target', 'Details', 'IP']}
        rows={s.data.map((a) => [ts(a.at), <span className="font-mono text-xs">{a.action}</span>, a.actor || '-', a.target || '-', Object.entries(a.detail || {}).map(([k, v]) => `${k}: ${v}`).join(', ') || '-', a.ip || '-'])}
        empty="No activity yet." />}
    </>
  )
}

function Guests() {
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const s = useLoad(() => staffApi.customers(term), [term])
  const [msg, setMsg] = useState(null)
  const reset = async (g) => {
    if (!window.confirm(`Reset the password for ${g.name} (${g.phone})? Their current password stops working.`)) return
    try {
      const r = await staffApi.resetGuestPassword(g.id)
      setMsg({ ok: true, t: `Temporary password for ${g.name} (${g.phone}): ${r.temporary_password}  — tell the guest; it is shown only once. They must change it after logging in.` })
      s.reload()
    } catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  return (
    <>
      <p className="mb-4 text-sm text-neutral-400">Guests who registered on the website. If someone forgets their password, reset it here and give them the temporary one.</p>
      <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()) }}>
        <input className="input" placeholder="Search name, mobile or email" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn btn-line">Search</button>
      </form>
      {msg && <p role="status" className={`mb-4 break-words text-sm ${msg.ok ? 'text-green-300' : 'text-red-300'}`}>{msg.t}</p>}
      <State s={s} />
      {s.data && <Table head={['Name', 'Mobile', 'Email', 'Joined', 'Last login', 'Status', 'Actions']} empty="No guests found."
        rows={s.data.map((g) => [g.name, g.phone, g.email, ts(g.created_at), ts(g.last_login_at), g.locked ? <span className="text-red-300">locked</span> : 'ok',
          <button className="text-gold underline" onClick={() => reset(g)}>Reset password</button>])} />}
    </>
  )
}

function Team({ me }) {
  const s = useLoad(() => staffApi.team(), [])
  const [f, setF] = useState({ username: '', password: '', role: 'counter' })
  const [msg, setMsg] = useState(null)
  const d = s.data
  const run = async (fn, ok) => {
    setMsg(null)
    try { await fn(); setMsg({ ok: true, t: ok }); s.reload() } catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  const reset = (u) => {
    const pw = window.prompt(`New password for ${u.username} (min 10 characters). They will be signed out.`)
    if (pw) run(() => staffApi.updateUser(u.id, { password: pw }), `Password changed for ${u.username}.`)
  }
  const roleLabel = { admin: 'Admin', staff: 'Gate scanner', counter: 'Counter (sells offline tickets)' }
  return (
    <>
      <p className="mb-4 text-sm text-neutral-400">Each person logs in with their own username and password. Counter accounts use <span className="text-gold">/counter</span> to sell offline tickets, gate accounts use <span className="text-gold">/staff</span> to scan. Up to {d?.max_admins || 3} admin accounts are allowed{d ? ` (${d.admins} in use)` : ''}.</p>
      {msg && <p role="status" className={`mb-4 text-sm ${msg.ok ? 'text-green-300' : 'text-red-300'}`}>{msg.t}</p>}
      <State s={s} />
      {d && <Table head={['Username', 'Role', 'Status', 'Actions']} rows={d.users.map((u) => [u.username + (u.username === me ? ' (you)' : ''), roleLabel[u.role], u.is_active ? <span className="text-green-300">active</span> : <span className="text-neutral-500">disabled</span>,
        <span className="flex flex-wrap justify-end gap-3"><button className="text-gold underline" onClick={() => reset(u)}>Change password</button>
          {u.username !== me && <button className="text-red-400 underline" onClick={() => run(() => staffApi.updateUser(u.id, { is_active: !u.is_active }), u.is_active ? `${u.username} disabled.` : `${u.username} enabled.`)}>{u.is_active ? 'Disable' : 'Enable'}</button>}</span>])} />}
      <h2 className="mb-3 mt-8 text-xl text-white">Add a person</h2>
      <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await staffApi.addUser(f); setF({ ...f, username: '', password: '' }) }, 'Account created.') }}>
        <input className="input" placeholder="Username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} />
        <input className="input" type="password" placeholder="Password (min 10)" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <select className="input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} aria-label="Role">
          <option value="counter">Counter (sells offline tickets)</option><option value="staff">Gate scanner</option><option value="admin">Admin</option>
        </select>
        <button className="btn btn-gold" disabled={!f.username || !f.password}>Create</button>
      </form>
    </>
  )
}
