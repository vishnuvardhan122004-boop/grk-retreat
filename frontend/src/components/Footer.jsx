import { Link } from 'react-router-dom'
import { LOGO } from '../assets'

export default function Footer({ event }) {
  return (
    <footer className="border-t border-white/10 bg-coal pb-28 pt-12 lg:pb-12">
      <div className="mx-auto grid max-w-6xl gap-8 px-5 md:grid-cols-3">
        <div>
          <p className="flex items-center gap-3 font-display text-2xl text-white"><img src={LOGO} alt="" width="48" height="48" className="h-12 w-12" />GRK <span className="text-gold">Retreat</span></p>
          <p className="mt-2 text-sm text-neutral-500">{event.organizer_name || 'Organiser details to be added'}</p>
        </div>
        <div className="text-sm text-neutral-400">
          <p>{event.contact_phone || 'Phone: to be added'}</p>
          <p>{event.contact_email || 'Email: to be added'}</p>
          <div className="mt-3 flex gap-4">
            {event.instagram_url && <a href={event.instagram_url} className="hover:text-gold">Instagram</a>}
            {event.facebook_url && <a href={event.facebook_url} className="hover:text-gold">Facebook</a>}
          </div>
        </div>
        <ul className="space-y-2 text-sm text-neutral-400">
          <li><Link className="hover:text-gold" to="/legal/terms">Terms & conditions</Link></li>
          <li><Link className="hover:text-gold" to="/legal/privacy">Privacy policy</Link></li>
        </ul>
      </div>
    </footer>
  )
}
