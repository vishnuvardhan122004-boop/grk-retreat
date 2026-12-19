import Section, { Img } from './Section'
import { artFor, posFor } from '../assets'

// Put the headline DJ act in the middle: centre of the list on phones, centre column of the first row on desktop.
const isDj = (x) => /\bdj\b/i.test(x.title || '')
const withDjAt = (arr, to) => {
  const k = arr.findIndex(isDj)
  if (k < 0 || arr.length < 3) return arr
  const c = [...arr]
  c.splice(to, 0, c.splice(k, 1)[0])
  return c
}

export default function Experiences({ event }) {
  // Use admin-defined experiences; otherwise derive from the confirmed programme.
  const items = event.experiences.length ? event.experiences : event.programme.map((p) => ({ ...p, details: '' }))
  if (!items.length) return null
  const list = withDjAt(items, Math.floor(items.length / 2))
  const wide = withDjAt(items, 1)
  return (
    <Section id="experiences" eyebrow="Included in your ticket" title="What awaits you">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((x, i) => (
          <article key={x.id} style={{ '--lg': wide.indexOf(x) }} className="group overflow-hidden border border-white/10 bg-ink lg:[order:var(--lg)]">
            <Img src={x.image || artFor(x.title, i)} position={x.image ? undefined : posFor(artFor(x.title, i))} alt={x.title} className="aspect-[4/3] w-full transition duration-700 group-hover:scale-[1.03]" />
            <div className="p-6">
              <span className="text-xs text-gold"><span className="lg:hidden">0{i + 1}</span><span className="hidden lg:inline">0{wide.indexOf(x) + 1}</span></span>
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
