import { Link } from 'react-router-dom'
import { Check } from 'lucide-react'
import Section from './Section'
import { inr } from '../lib'

export default function Tickets({ event }) {
  return (
    <Section id="tickets" eyebrow="Tickets" title="Secure your place">
      {event.ticket_types.length === 0 && <p className="text-neutral-400">Tickets are not on sale yet.</p>}
      <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        {event.ticket_types.map((t) => {
          const soldOut = t.available <= 0
          const disabled = soldOut || !t.on_sale
          return (
            <div key={t.id} className="flex flex-col border border-gold/40 bg-coal p-7">
              <h3 className="text-2xl text-white">{t.name}</h3>
              <p className="mt-4 font-display text-5xl text-gold">{inr(t.price)}</p>
              <p className="mt-1 text-xs uppercase tracking-widest text-neutral-500">per person{Number(event.tax_percent) > 0 ? ' + taxes' : ''}</p>
              <ul className="mt-6 flex-1 space-y-3">
                {t.benefits.map((b) => <li key={b} className="flex gap-3 text-neutral-300"><Check size={18} className="mt-0.5 shrink-0 text-gold" />{b}</li>)}
              </ul>
              <p className={`mt-6 text-sm ${t.available <= 20 && !soldOut ? 'text-amber-400' : 'text-neutral-500'}`}>
                {soldOut ? 'Sold out' : t.available <= 20 ? `Only ${t.available} left` : 'Available'}
              </p>
              <Link to={disabled ? '#' : `/book?ticket=${t.id}`} aria-disabled={disabled}
                className={`btn btn-gold mt-4 ${disabled ? 'pointer-events-none opacity-40' : ''}`}>
                {soldOut ? 'Sold out' : t.on_sale ? 'Book now' : 'Not on sale'}
              </Link>
            </div>
          )
        })}
      </div>
    </Section>
  )
}
