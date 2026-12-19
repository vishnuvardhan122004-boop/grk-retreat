import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CalendarDays, MapPin, PartyPopper, Sparkles } from 'lucide-react'
import Countdown from './Countdown'
import { fmtDate } from '../lib'
import { FALLBACK_HERO } from '../assets'

export default function Hero({ event }) {
  const uploaded = event.images.filter((i) => i.placement === 'hero')
  const slides = uploaded.length ? uploaded : FALLBACK_HERO
  const [idx, setIdx] = useState(0)
  useEffect(() => {
    if (slides.length < 2) return
    const t = setInterval(() => setIdx((i) => (i + 1) % slides.length), 6000)
    return () => clearInterval(t)
  }, [slides.length])

  return (
    <section className="relative flex min-h-[100svh] items-end overflow-hidden pb-16 pt-24 sm:items-center sm:pb-0">
      <div className="absolute inset-0 bg-gradient-to-br from-ash via-ink to-ink" aria-hidden />
      {slides.map((s, i) => (
        <img key={s.id} src={s.url} alt={s.alt_text || event.name} fetchPriority={i === 0 ? 'high' : 'low'}
          style={{ objectPosition: /hero-garden/.test(s.url) ? '88% 50%' : undefined }} className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-1000 ${i === idx ? 'opacity-95' : 'opacity-0'}`} />
      ))}
      <div className="absolute inset-0 bg-gradient-to-t from-ink via-ink/75 to-ink/45" aria-hidden />
      <div className="relative mx-auto w-full max-w-6xl px-5">
        <Sparks />
        <p className="fade-up inline-flex items-center gap-2 border border-gold/50 bg-ink/70 px-3 py-2 text-[11px] font-semibold uppercase tracking-[0.18em] sm:px-4 sm:text-xs sm:tracking-[0.25em] text-gold backdrop-blur">
          <PartyPopper size={16} />New Year&apos;s Eve 2026 → 2027<Sparkles size={16} />
        </p>
        <h1 className="fade-up mt-4 max-w-3xl text-4xl leading-tight text-white sm:text-6xl lg:text-7xl">{event.name.split(/(GRK)/).map((w, i) => w === 'GRK'
          ? <span key={i} className="bg-gradient-to-r from-orange-400 via-rose-500 to-fuchsia-500 bg-clip-text text-transparent">GRK</span>
          : w)}</h1>
        <p className="fade-up nye-glow mt-4 font-display text-3xl italic sm:text-5xl">Welcome 2027 with a bang</p>
        <p className="fade-up mt-5 max-w-xl text-lg text-neutral-300">{event.tagline || event.description}</p>
        <div className="fade-up mt-6 flex flex-col gap-2 text-neutral-200 sm:flex-row sm:gap-8">
          <span className="flex items-center gap-2"><CalendarDays size={18} className="text-gold" />{fmtDate(event.start_at)}</span>
          <span className="flex items-center gap-2"><MapPin size={18} className="text-gold" />{event.venue_name}</span>
        </div>
        <div className="fade-up mt-8 flex flex-col gap-3 sm:flex-row">
          <Link to="/book" className="btn btn-gold">Book your ticket</Link>
          <a href="#about" className="btn btn-line">Explore event</a>
        </div>
        <div className="mt-10">
          <p className="mb-3 text-xs uppercase tracking-[0.3em] text-gold">Counting down to the party</p>
          <Countdown to={event.start_at} />
        </div>
        {slides.length > 1 && (
          <div className="mt-8 flex gap-2" role="tablist" aria-label="Hero images">
            {slides.map((s, i) => <button key={s.id} onClick={() => setIdx(i)} aria-label={`Image ${i + 1}`} aria-selected={i === idx}
              className={`h-1 w-8 transition ${i === idx ? 'bg-gold' : 'bg-white/30'}`} />)}
          </div>
        )}
      </div>
    </section>
  )
}

const SPARKS = Array.from({ length: 22 }, (_, i) => ({
  left: (i * 47) % 100, size: 3 + (i % 4), delay: (i % 9) * 0.7, dur: 5 + (i % 5) * 1.5,
  color: ['#e3c98f', '#f43f5e', '#22d3ee', '#d946ef', '#fbbf24'][i % 5],
}))
function Sparks() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      {SPARKS.map((s, i) => (
        <span key={i} className="spark" style={{ left: `${s.left}%`, width: s.size, height: s.size, background: s.color, animationDelay: `${s.delay}s`, animationDuration: `${s.dur}s` }} />
      ))}
    </div>
  )
}
