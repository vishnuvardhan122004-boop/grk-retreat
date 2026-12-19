import Section, { Placeholder } from './Section'
import { isPlaceholder } from '../lib'

// Standing policies shown on every build. Anything the organiser adds in the console is shown too;
// a built-in card is skipped when the console already has a rule on the same topic.
const POLICIES = [
  { match: /alcohol|liquor|drink/i, title: 'No alcohol', body: 'Alcohol is strictly prohibited: no entry with alcohol and no consumption on the premises.' },
  { match: /cctv|security|safety/i, title: 'CCTV & security', body: 'The whole venue is covered by CCTV, with trained security staff and bouncers on duty all night.' },
  { match: /family|women|ladies/i, title: 'Safe for families and women', body: 'Your family and the women in your group are protected by our security team. You can enjoy the night without worry. Report any problem to staff and it will be handled at once.' },
  { match: /entry|couple/i, title: 'Entry policy', body: 'Open to couples and families. Entry only with a valid QR ticket.' },
  { match: /child|kid|age/i, title: 'Children', body: 'Parents are welcome to bring children below the age of 5.' },
  { match: /re-?entry/i, title: 'No re-entry', body: 'There is no re-entry. Once you leave the venue you cannot come back in, so please plan accordingly.' },
  { match: /refund|cancel/i, title: 'No refunds', body: 'All tickets are non-refundable.' },
]

export default function Rules({ event }) {
  const rules = event.rules.filter((r) => !isPlaceholder(r.body))
  const extra = POLICIES.filter((p) => !rules.some((r) => p.match.test(r.title)))
  const all = [...rules, ...extra.map((p, i) => ({ id: `p${i}`, title: p.title, body: p.body }))]
  return (
    <Section id="rules" eyebrow="Please read" title="Event rules & conditions">
      {event.min_age && <p className="mb-6 text-neutral-300">Minimum age: <strong className="text-white">{event.min_age}+</strong></p>}
      <div className="grid gap-px bg-white/10 md:grid-cols-2">
        {all.map((r) => (
          <div key={r.id} className="bg-ink p-6">
            <h3 className="text-xl text-white">{r.title}</h3>
            <div className="mt-2 text-neutral-400">{r.body || <Placeholder />}</div>
          </div>
        ))}
      </div>
    </Section>
  )
}
