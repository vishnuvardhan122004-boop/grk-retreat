import Section, { Img, Placeholder } from './Section'
import { isPlaceholder } from '../lib'
import { FALLBACK_ABOUT } from '../assets'

export default function About({ event }) {
  const up = event.images.filter((i) => i.placement === 'about')
  const imgs = up.length ? up : FALLBACK_ABOUT
  return (
    <Section id="about" eyebrow="The night" title="Fire, music and a new year to remember">
      <div className="grid gap-10 md:grid-cols-2 md:items-center">
        <div className="space-y-5 text-lg leading-relaxed text-neutral-300">
          <p>{event.description}</p>
          {event.about_text && (isPlaceholder(event.about_text) ? <Placeholder>About copy to be supplied</Placeholder> : <p>{event.about_text}</p>)}
        </div>
        {imgs.length > 1 ? (
          <div className="grid grid-cols-2 gap-3">
            <Img src={imgs[0]?.url} alt={imgs[0]?.alt_text} className="aspect-[3/4] w-full" />
            <Img src={imgs[1]?.url} alt={imgs[1]?.alt_text} className="mt-8 aspect-[3/4] w-full" />
          </div>
        ) : (
          <Img src={imgs[0]?.url} alt={imgs[0]?.alt_text} className="aspect-[4/3] w-full" />
        )}
      </div>
    </Section>
  )
}
