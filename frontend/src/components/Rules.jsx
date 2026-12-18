import Section, { Placeholder } from './Section'
import { isPlaceholder } from '../lib'

export default function Rules({ event }) {
  return (
    <Section id="rules" eyebrow="Please read" title="Event rules & conditions">
      {event.min_age && <p className="mb-6 text-neutral-300">Minimum age: <strong className="text-white">{event.min_age}+</strong></p>}
      <div className="grid gap-px bg-white/10 md:grid-cols-2">
        {event.rules.map((r) => (
          <div key={r.id} className="bg-ink p-6">
            <h3 className="text-xl text-white">{r.title}</h3>
            <div className="mt-2 text-neutral-400">{isPlaceholder(r.body) ? <Placeholder /> : r.body}</div>
          </div>
        ))}
      </div>
    </Section>
  )
}
