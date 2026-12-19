import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Menu, X } from 'lucide-react'
import { LOGO } from '../assets'

const links = [['about', 'About'], ['experiences', 'Experiences'], ['programme', 'Programme'], ['tickets', 'Tickets'], ['gallery', 'Gallery'], ['venue', 'Venue'], ['faq', 'FAQ']]

export default function Navbar() {
  const [open, setOpen] = useState(false)
  const home = useLocation().pathname === '/'
  const href = (id) => (home ? `#${id}` : `/#${id}`)
  return (
    <header className="fixed inset-x-0 top-0 z-40 border-b border-white/10 bg-ink/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
        <Link to="/" className="flex items-center gap-2.5 font-display text-xl tracking-wide text-white" aria-label="GRK Retreat home"><img src={LOGO} alt="GRK" width="69" height="44" className="h-11 w-auto" /><span className="text-gold">Retreat</span></Link>
        <nav className="hidden items-center gap-7 lg:flex" aria-label="Main">
          {links.map(([id, l]) => <a key={id} href={href(id)} className="text-sm text-neutral-300 transition hover:text-gold">{l}</a>)}
          <Link to="/my-tickets" className="text-sm text-neutral-300 transition hover:text-gold">My tickets</Link>
          <Link to="/book" className="btn btn-gold !min-h-[40px] !px-5">Book ticket</Link>
        </nav>
        <button className="p-2 text-white lg:hidden" onClick={() => setOpen(!open)} aria-label={open ? 'Close menu' : 'Open menu'} aria-expanded={open}>
          {open ? <X /> : <Menu />}
        </button>
      </div>
      {open && (
        <nav className="border-t border-white/10 bg-ink px-5 pb-6 lg:hidden" aria-label="Mobile">
          {links.map(([id, l]) => <a key={id} href={href(id)} onClick={() => setOpen(false)} className="block border-b border-white/5 py-4 text-neutral-200">{l}</a>)}
          <Link to="/my-tickets" onClick={() => setOpen(false)} className="block border-b border-white/5 py-4 text-gold">My tickets</Link>
        </nav>
      )}
    </header>
  )
}
