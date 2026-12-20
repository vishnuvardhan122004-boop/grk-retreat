import Section, { Img } from './Section'
import { artFor, posFor } from '../assets'

export default function Experiences({ event }) {
  // Use admin-defined experiences; otherwise derive from the confirmed programme.
  const all = event.experiences.length ? event.experiences : event.programme.map((p) => ({ ...p, details: '' }))
  const items = all.filter((x) => x.title.trim().toLowerCase() !== 'entertainment programs') // organiser asked to hide this card
  if (!items.length) return null
  return (
    <Section id="experiences" eyebrow="Included in your ticket" title="What awaits you">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((x, i) => (
          <article key={x.id} className="group overflow-hidden border border-white/10 bg-ink">
            <Img src={x.image || artFor(x.title, i)} position={x.image ? undefined : posFor(artFor(x.title, i))} alt={x.title} className="aspect-[4/3] w-full transition duration-700 group-hover:scale-[1.03]" />
            <div className="p-6">
              <span className="text-xs text-gold">0{i + 1}</span>
              <h3 className="mt-1 text-2xl text-white">{x.title}</h3>
              {x.description && <p className="mt-2 text-neutral-400">{x.description}</p>}
              {x.details && <p className="mt-3 text-sm text-neutral-500">{x.details}</p>}
            </div>
          </article>
        ))}
      </div>
    </Section>
  )
}
