import { useEffect, useState } from 'react'
import { ChevronDown, Plus, Save, Trash2 } from 'lucide-react'
import { staffApi } from '../services/api'

// ---------- tiny form helpers ----------
const toIST = (iso) => {
  if (!iso) return ''
  const p = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(iso))
  return p.replace(' ', 'T')
}
const fromIST = (v) => (v ? `${v}:00+05:30` : null)

function Field({ f, value, onChange }) {
  const id = `f-${f.key}-${Math.random().toString(36).slice(2, 7)}`
  const base = 'input'
  let input
  if (f.type === 'textarea') input = <textarea id={id} rows={f.rows || 3} className={`${base} py-3`} value={value ?? ''} onChange={(e) => onChange(e.target.value)} />
  else if (f.type === 'select') input = <select id={id} className={base} value={value ?? ''} onChange={(e) => onChange(e.target.value)}>{f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
  else if (f.type === 'checkbox') return (
    <label className="flex min-h-[48px] cursor-pointer items-center gap-3 text-neutral-200"><input type="checkbox" className="h-5 w-5 accent-[#c9a45c]" checked={!!value} onChange={(e) => onChange(e.target.checked)} />{f.label}</label>
  )
  else if (f.type === 'datetime') input = <input id={id} type="datetime-local" className={base} value={toIST(value)} onChange={(e) => onChange(fromIST(e.target.value))} />
  else input = <input id={id} type={f.type || 'text'} className={base} value={value ?? ''} step={f.step} min={f.min} onChange={(e) => onChange(f.type === 'number' ? e.target.value : e.target.value)} />
  return (
    <div className={f.wide ? 'sm:col-span-2' : ''}>
      <label htmlFor={id} className="mb-1 block text-xs uppercase tracking-wider text-neutral-500">{f.label}</label>
      {input}
      {f.hint && <p className="mt-1 text-xs text-neutral-500">{f.hint}</p>}
    </div>
  )
}

function useToast() {
  const [t, setT] = useState(null)
  const show = (msg, ok = true) => { setT({ msg, ok }); setTimeout(() => setT(null), 4000) }
  const node = t && <div role="status" className={`fixed bottom-6 left-1/2 z-50 -translate-x-1/2 px-5 py-3 text-sm ${t.ok ? 'bg-green-700 text-white' : 'bg-red-700 text-white'}`}>{t.msg}</div>
  return [show, node]
}

function Panel({ title, children, defaultOpen = false, count }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <section className="mb-4 border border-white/10">
      <button className="flex min-h-[56px] w-full items-center justify-between gap-3 bg-coal px-4 sm:px-5 text-left text-lg text-white" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span>{title}{count !== undefined && <span className="ml-2 text-sm text-neutral-500">({count})</span>}</span>
        <ChevronDown className={`text-gold transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && <div className="p-4 sm:p-5">{children}</div>}
    </section>
  )
}

// ---------- Event details ----------
const EVENT_FIELDS = [
  { key: 'is_published', type: 'checkbox', label: 'Published (visible on the website)', wide: true },
  { key: 'name', label: 'Event name', wide: true },
  { key: 'tagline', label: 'Tagline', wide: true },
  { key: 'description', type: 'textarea', label: 'Short description', wide: true },
  { key: 'about_text', type: 'textarea', rows: 5, label: 'About the event', wide: true },
  { key: 'start_at', type: 'datetime', label: 'Starts (IST)' },
  { key: 'end_at', type: 'datetime', label: 'Ends (IST)' },
  { key: 'last_entry_at', type: 'datetime', label: 'Last entry at the gate (IST)', hint: 'The scanner refuses guests after this time. Blank = no limit.' },
  { key: 'venue_name', label: 'Venue name' },
  { key: 'min_age', type: 'number', label: 'Minimum age (blank = none)' },
  { key: 'venue_address', type: 'textarea', label: 'Full address', wide: true },
  { key: 'map_embed_url', label: 'Google Maps embed URL', wide: true, hint: 'Google Maps → Share → Embed a map → copy the src="…" link.' },
  { key: 'parking_info', type: 'textarea', label: 'Parking information' },
  { key: 'directions', type: 'textarea', label: 'Directions' },
  { key: 'contact_phone', label: 'Phone number' },
  { key: 'contact_email', type: 'email', label: 'Email' },
  { key: 'instagram_url', label: 'Instagram link' },
  { key: 'facebook_url', label: 'Facebook link' },
  { key: 'organizer_name', label: 'Organizer name', wide: true },
  { key: 'tax_percent', type: 'number', step: '0.01', label: 'Extra charge % added at checkout', hint: 'Keep 0 so the price shown is the price paid.' },
  { key: 'max_tickets_per_person', type: 'number', label: 'Max tickets per mobile / email', hint: 'Total one person can hold across all bookings. 0 = no limit.' },
  { key: 'convenience_fee_percent', type: 'number', step: '0.01', label: 'Convenience fee %' },
  { key: 'platform_fee', type: 'number', step: '1', label: 'Platform fee per booking (₹)' },
  { key: 'terms_text', type: 'textarea', rows: 6, label: 'Terms & conditions', wide: true },
  { key: 'privacy_text', type: 'textarea', rows: 4, label: 'Privacy policy', wide: true },
]

function EventDetails({ toast }) {
  const [ev, setEv] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { staffApi.getEvent().then(setEv).catch((e) => toast(e.message, false)) }, [])
  if (!ev) return <p className="text-neutral-400">Loading…</p>
  async function save() {
    setBusy(true)
    try {
      const body = { ...ev, min_age: ev.min_age === '' ? null : ev.min_age, end_at: ev.end_at || null, last_entry_at: ev.last_entry_at || null }
      setEv(await staffApi.saveEvent(body)); toast('Event details saved')
    } catch (e) { toast(e.message, false) } finally { setBusy(false) }
  }
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">{EVENT_FIELDS.map((f) => <Field key={f.key} f={f} value={ev[f.key]} onChange={(v) => setEv({ ...ev, [f.key]: v })} />)}</div>
      <button className="btn btn-gold mt-6" disabled={busy} onClick={save}><Save size={16} />{busy ? 'Saving…' : 'Save event details'}</button>
    </>
  )
}

// ---------- Generic list editor (rows saved individually) ----------
function ListEditor({ res, fields, blank, toast, label, onCount, showImage, thumbKey = 'url' }) {
  const [rows, setRows] = useState(null)
  const load = () => staffApi.list(res).then((r) => { setRows(r); onCount?.(r.length) }).catch((e) => toast(e.message, false))
  useEffect(() => { load() }, [])
  if (!rows) return <p className="text-neutral-400">Loading…</p>

  const patch = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v, _dirty: true } : r)))
  async function save(i) {
    const r = rows[i]
    const data = Object.fromEntries(fields.map((f) => [f.key, r[f.key] === '' && f.nullable ? null : r[f.key]]).filter(([, v]) => v !== undefined))
    let body = data
    if (r._file) {
      body = new FormData()
      Object.entries(data).forEach(([k, v]) => v !== null && body.append(k, v))
      body.append('image', r._file)
    }
    try {
      const saved = r.id ? await staffApi.update(res, r.id, body) : await staffApi.create(res, body)
      setRows(rows.map((x, j) => (j === i ? saved : x))); toast('Saved')
      if (!r.id) onCount?.(rows.length)
    } catch (e) { toast(e.message, false) }
  }
  async function del(i) {
    const r = rows[i]
    if (r.id) {
      if (!confirm('Delete this permanently?')) return
      try { await staffApi.remove(res, r.id) } catch (e) { return toast(e.message, false) }
    }
    const next = rows.filter((_, j) => j !== i); setRows(next); onCount?.(next.length); toast('Deleted')
  }

  return (
    <div className="space-y-4">
      {rows.length === 0 && <p className="text-neutral-500">Nothing here yet.</p>}
      {rows.map((r, i) => (
        <div key={r.id ?? `new-${i}`} className="border border-white/10 bg-ink p-4">
          {r.sold !== undefined && <p className="mb-3 text-sm text-gold">Sold or held: {r.sold} · Still available: {r.available}</p>}
          <div className="grid gap-3 sm:grid-cols-2">
            {showImage && (
              <div className="sm:col-span-2 flex flex-wrap items-center gap-4">
                {r[thumbKey] && <img src={r[thumbKey]} alt="" className="h-16 w-24 object-cover" />}
                <label className="text-sm text-neutral-400">Image <input type="file" accept="image/jpeg,image/png,image/webp" className="block text-xs" onChange={(e) => patch(i, '_file', e.target.files[0])} /></label>
              </div>
            )}
            {fields.map((f) => <Field key={f.key} f={f} value={r[f.key]} onChange={(v) => patch(i, f.key, v)} />)}
          </div>
          <div className="mt-4 flex flex-wrap gap-3">
            <button className="btn btn-gold !min-h-[40px] !px-5" onClick={() => save(i)}><Save size={14} />{r.id ? 'Save' : 'Add'}</button>
            <button className="btn btn-line !min-h-[40px] !px-5" onClick={() => del(i)}><Trash2 size={14} />Delete</button>
            {r._dirty && <span className="self-center text-xs text-amber-300">Unsaved changes</span>}
          </div>
        </div>
      ))}
      <button className="btn btn-line !min-h-[44px]" onClick={() => setRows([...rows, { ...blank }])}><Plus size={16} />Add {label}</button>
    </div>
  )
}

const order = { key: 'order', type: 'number', label: 'Order (small = first)' }
const SECTIONS = {
  images: {
    title: 'Images (hero carousel, about)', label: 'image', showImage: true,
    blank: { placement: 'about', order: 0, caption: '', alt_text: '', is_active: true },
    fields: [
      { key: 'placement', type: 'select', label: 'Where it appears', options: [['hero', 'Hero carousel (top of page)'], ['about', 'About section']] },
      order,
      { key: 'caption', label: 'Caption' },
      { key: 'alt_text', label: 'Short description (for accessibility)' },
      { key: 'is_active', type: 'checkbox', label: 'Visible on the website' },
    ],
  },
  tickets: {
    title: 'Tickets, prices & stock', label: 'ticket type',
    blank: { name: '', price: '699', total_inventory: 100, offline_inventory: 0, min_per_booking: 1, max_per_booking: 10, benefits: '', description: '', is_active: true, order: 0 },
    fields: [
      { key: 'name', label: 'Ticket name' },
      { key: 'price', type: 'number', step: '0.01', label: 'Price per ticket (₹)' },
      { key: 'total_inventory', type: 'number', min: 0, label: 'Online tickets (website sales)', hint: 'Cannot go below tickets already sold or held online.' },
      { key: 'offline_inventory', type: 'number', min: 0, label: 'Offline tickets (counter, cash/UPI)', hint: 'Sold on the /counter page. Separate from online stock.' },
      { key: 'max_per_booking', type: 'number', label: 'Max per booking' },
      { key: 'min_per_booking', type: 'number', label: 'Min per booking' },
      { key: 'sale_starts_at', type: 'datetime', label: 'Sales open (blank = now)', nullable: true },
      { key: 'sale_ends_at', type: 'datetime', label: 'Sales close (blank = never)', nullable: true },
      { key: 'benefits', type: 'textarea', label: "What's included (one per line)", wide: true, rows: 5 },
      { key: 'description', type: 'textarea', label: 'Description', wide: true },
      { key: 'is_active', type: 'checkbox', label: 'On sale (untick to hide/stop sales)' },
      order,
    ],
  },
  programme: {
    title: 'Programme / schedule', label: 'programme item', blank: { title: '', description: '', start_time: null, end_time: null, order: 0 },
    fields: [{ key: 'title', label: 'Activity', wide: true }, { key: 'start_time', type: 'time', label: 'Start time', nullable: true }, { key: 'end_time', type: 'time', label: 'End time', nullable: true }, { key: 'description', type: 'textarea', label: 'Description', wide: true }, order],
  },
  experiences: {
    title: 'Experiences (cards with photo)', label: 'experience', showImage: true, blank: { title: '', description: '', details: '', order: 0, is_active: true },
    fields: [{ key: 'title', label: 'Title', wide: true }, { key: 'description', type: 'textarea', label: 'Description', wide: true }, { key: 'details', label: 'Extra detail' }, order, { key: 'is_active', type: 'checkbox', label: 'Visible' }],
  },
  inclusions: {
    title: "What's included / excluded", label: 'item', blank: { kind: 'standard', text: '', order: 0 },
    fields: [{ key: 'kind', type: 'select', label: 'Type', options: [['standard', 'Standard inclusion'], ['premium', 'Premium inclusion'], ['addon', 'Optional paid add-on'], ['exclusion', 'Not included']] }, { key: 'text', label: 'Text' }, order],
  },
  rules: {
    title: 'Rules & conditions', label: 'rule', blank: { title: '', body: '', order: 0 },
    fields: [{ key: 'title', label: 'Title', wide: true }, { key: 'body', type: 'textarea', label: 'Text', wide: true, rows: 4 }, order],
  },
  faqs: {
    title: 'FAQ', label: 'question', blank: { question: '', answer: '', order: 0 },
    fields: [{ key: 'question', label: 'Question', wide: true }, { key: 'answer', type: 'textarea', label: 'Answer', wide: true, rows: 4 }, order],
  },
}

function Section({ res, toast, open }) {
  const [count, setCount] = useState()
  const s = SECTIONS[res]
  return (
    <Panel title={s.title} count={count} defaultOpen={open}>
      <ListEditor res={res} toast={toast} onCount={setCount} {...s} />
    </Panel>
  )
}

export default function EditSite() {
  const [toast, node] = useToast()
  return (
    <div>
      <p className="mb-5 text-sm text-neutral-400">Changes go live on the website immediately after you press Save on each item.</p>
      <Panel title="Event details, contact & legal text" defaultOpen><EventDetails toast={toast} /></Panel>
      <Section res="tickets" toast={toast} />
      <Section res="images" toast={toast} />
      <Section res="programme" toast={toast} />
      <Section res="experiences" toast={toast} />
      <Section res="inclusions" toast={toast} />
      <Section res="rules" toast={toast} />
      <Section res="faqs" toast={toast} />
      {node}
    </div>
  )
}
