import { Link } from 'react-router-dom'
import { LOGO_FULL } from '../assets'

export default function Footer({ event }) {
  return (
    <footer className="border-t border-white/10 bg-coal pb-28 pt-12 lg:pb-12">
      <div className="mx-auto grid max-w-6xl gap-8 px-5 md:grid-cols-3">
        <div>
          <img src={LOGO_FULL} alt="GRK Retreat" width="198" height="112" className="h-28 w-auto" />
          <p className="mt-2 text-sm text-neutral-500">{event.organizer_name}</p>
        </div>
        <div className="text-sm text-neutral-400">
          {event.contact_phone && <p><a className="hover:text-gold" href={`tel:${event.contact_phone.replace(/[^+\d]/g, '')}`}>{event.contact_phone}</a></p>}
          {event.contact_email && <p><a className="hover:text-gold" href={`mailto:${event.contact_email}`}>{event.contact_email}</a></p>}
          <div className="mt-3 flex gap-4">
            {event.instagram_url && <a href={event.instagram_url} className="hover:text-gold">Instagram</a>}
            {event.facebook_url && <a href={event.facebook_url} className="hover:text-gold">Facebook</a>}
          </div>
        </div>
        <ul className="space-y-2 text-sm text-neutral-400">
          <li><Link className="hover:text-gold" to="/contact">Contact us</Link></li>
          <li><Link className="hover:text-gold" to="/terms">Terms & conditions</Link></li>
          <li><Link className="hover:text-gold" to="/refund-policy">Refunds & Cancellations</Link></li>
          <li><Link className="hover:text-gold" to="/privacy">Privacy policy</Link></li>
        </ul>
      </div>
    </footer>
  )
}
