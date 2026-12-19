import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, X } from 'lucide-react'
import Section from './Section'
import { FALLBACK_GALLERY } from '../assets'

export default function Gallery({ event }) {
  const up = event.images.filter((i) => i.placement === 'gallery')
  const imgs = up.length ? up : FALLBACK_GALLERY
  const [open, setOpen] = useState(null)
  useEffect(() => {
    if (open === null) return
    const k = (e) => {
      if (e.key === 'Escape') setOpen(null)
      if (e.key === 'ArrowRight') setOpen((i) => (i + 1) % imgs.length)
      if (e.key === 'ArrowLeft') setOpen((i) => (i - 1 + imgs.length) % imgs.length)
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [open, imgs.length])

  return (
    <Section id="gallery" eyebrow="Moments" title="Gallery">
      {imgs.length === 0 ? <p className="text-neutral-500">Event photographs will appear here.</p> : (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
          {imgs.map((im, i) => (
            <button key={im.id} onClick={() => setOpen(i)} className={`group overflow-hidden aspect-[4/3]`} aria-label={`Open image ${i + 1}`}>
              <img src={im.url} alt={im.alt_text || im.caption} loading="lazy" decoding="async" className="h-full w-full object-cover transition duration-700 group-hover:scale-105" />
            </button>
          ))}
        </div>
      )}
      {open !== null && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/95 p-4" role="dialog" aria-modal="true" onClick={() => setOpen(null)}>
          <button className="absolute right-4 top-4 p-3 text-white" aria-label="Close" onClick={() => setOpen(null)}><X /></button>
          <button className="absolute left-2 p-3 text-white" aria-label="Previous" onClick={(e) => { e.stopPropagation(); setOpen((open - 1 + imgs.length) % imgs.length) }}><ChevronLeft size={32} /></button>
          <img src={imgs[open].url} alt={imgs[open].alt_text} className="max-h-[88vh] max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
          <button className="absolute right-2 p-3 text-white" aria-label="Next" onClick={(e) => { e.stopPropagation(); setOpen((open + 1) % imgs.length) }}><ChevronRight size={32} /></button>
        </div>
      )}
    </Section>
  )
}
