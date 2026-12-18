import Section from './Section'
import { fmtClock } from '../lib'

export default function Programme({ event }) {
  if (!event.programme.length) return null
  return (
    <Section id="programme" eyebrow="Schedule" title="The programme">
      <ol className="relative ml-2 border-l border-gold/40">
        {event.programme.map((p) => (
          <li key={p.id} className="relative pb-10 pl-8 last:pb-0">
            <span className="absolute -left-[5px] top-2 h-2.5 w-2.5 rounded-full bg-gold" />
            {p.start_time && <p className="text-sm text-gold">{fmtClock(p.start_time)}{p.end_time && ` – ${fmtClock(p.end_time)}`}</p>}
            <h3 className="text-2xl text-white">{p.title}</h3>
            {p.description && <p className="mt-1 max-w-xl text-neutral-400">{p.description}</p>}
          </li>
        ))}
      </ol>
      <p className="mt-8 text-sm text-neutral-500">Detailed timings will be announced by the organiser.</p>
    </Section>
  )
}
