import { Mail, MapPin, Phone, Car, Navigation } from 'lucide-react'
import Section, { Placeholder } from './Section'
import { isPlaceholder } from '../lib'

const DIRECTIONS = 'https://www.google.com/maps/dir/?api=1&destination=13.8023799,77.5051208'

const Row = ({ icon: Icon, label, value }) => (
  <div className="flex gap-4">
    <Icon className="mt-1 shrink-0 text-gold" size={20} />
    <div><p className="text-xs uppercase tracking-widest text-neutral-500">{label}</p>
      <div className="mt-1 text-neutral-200">{!value || isPlaceholder(value) ? <Placeholder /> : value}</div></div>
  </div>
)

export default function Venue({ event }) {
  return (
    <Section id="venue" eyebrow="Find us" title={event.venue_name}>
      <div className="grid gap-10 md:grid-cols-2">
        <div className="space-y-6">
          <Row icon={MapPin} label="Address" value={event.venue_address} />
          <Row icon={Car} label="Parking & directions" value={[event.parking_info, event.directions].filter(Boolean).join(' · ')} />
          <Row icon={Phone} label="Phone" value={event.contact_phone} />
          <Row icon={Mail} label="Email" value={event.contact_email} />
        </div>
        {event.map_embed_url
          ? <div className="flex flex-col gap-3">
              <iframe title="Map" src={event.map_embed_url} loading="lazy" allowFullScreen className="h-72 w-full border-0 md:h-80" referrerPolicy="no-referrer-when-downgrade" />
              <a className="btn btn-line" href={DIRECTIONS} target="_blank" rel="noreferrer"><Navigation size={16} />Get directions</a>
            </div>
          : <div className="flex h-72 items-center justify-center border border-dashed border-white/20 text-neutral-500"><Placeholder>Google Maps embed to be added</Placeholder></div>}
      </div>
    </Section>
  )
}
