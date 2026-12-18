import { Check, X } from 'lucide-react'
import Section from './Section'

const groups = [['standard', 'Standard inclusions'], ['premium', 'Premium inclusions'], ['addon', 'Optional paid add-ons'], ['exclusion', 'Not included']]

export default function Inclusions({ event }) {
  const shown = groups.filter(([k]) => event.inclusions.some((i) => i.kind === k))
  if (!shown.length) return null
  return (
    <Section id="included" eyebrow="Clarity" title="What's included">
      <div className="grid gap-8 sm:grid-cols-2">
        {shown.map(([k, label]) => (
          <div key={k} className="border-t border-gold/40 pt-5">
            <h3 className="text-xl text-white">{label}</h3>
            <ul className="mt-4 space-y-3">
              {event.inclusions.filter((i) => i.kind === k).map((i) => (
                <li key={i.id} className="flex gap-3 text-neutral-300">
                  {k === 'exclusion' ? <X size={18} className="mt-0.5 shrink-0 text-neutral-500" /> : <Check size={18} className="mt-0.5 shrink-0 text-gold" />}{i.text}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Section>
  )
}
