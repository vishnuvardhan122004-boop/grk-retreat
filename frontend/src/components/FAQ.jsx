import { useState } from 'react'
import { Plus } from 'lucide-react'
import Section, { Placeholder } from './Section'
import { isPlaceholder } from '../lib'

export default function FAQ({ event }) {
  const [open, setOpen] = useState(null)
  return (
    <Section id="faq" eyebrow="Questions" title="FAQ">
      <div className="divide-y divide-white/10 border-y border-white/10">
        {event.faqs.map((f) => (
          <div key={f.id}>
            <button className="flex min-h-[56px] w-full items-center justify-between gap-4 py-4 text-left text-lg text-white" aria-expanded={open === f.id}
              onClick={() => setOpen(open === f.id ? null : f.id)}>
              {f.question}<Plus className={`shrink-0 text-gold transition ${open === f.id ? 'rotate-45' : ''}`} />
            </button>
            {open === f.id && <div className="pb-5 text-neutral-400">{isPlaceholder(f.answer) ? <Placeholder /> : f.answer}</div>}
          </div>
        ))}
      </div>
    </Section>
  )
}
