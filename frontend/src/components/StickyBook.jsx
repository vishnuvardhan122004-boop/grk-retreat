import { Link } from 'react-router-dom'

export default function StickyBook({ event }) {
  const t = event.ticket_types[0]
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 border-t border-gold/30 bg-ink/95 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur lg:hidden">
      <Link to="/book" className="btn btn-gold w-full">Book ticket{t ? ` · ₹${Number(t.price)}` : ''}</Link>
    </div>
  )
}
