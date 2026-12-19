import { useEffect } from 'react'
import Navbar from '../components/Navbar'
import Hero from '../components/Hero'
import Ribbon from '../components/Ribbon'
import About from '../components/About'
import Experiences from '../components/Experiences'
import Programme from '../components/Programme'
import Tickets from '../components/Tickets'
import Inclusions from '../components/Inclusions'
import Rules from '../components/Rules'
import Gallery from '../components/Gallery'
import Venue from '../components/Venue'
import FAQ from '../components/FAQ'
import Footer from '../components/Footer'
import StickyBook from '../components/StickyBook'
import { ErrorState, Loading } from '../components/Status'
import { useEvent } from '../hooks/useEvent'

export default function Home() {
  const { event, loading, error, preview, reload } = useEvent()
  useEffect(() => { if (event) document.title = `${event.name} · ${event.venue_name}` }, [event])
  return (
    <>
      <Navbar />
      {loading && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {event && (
        <main>
          {preview && <div className="fixed left-0 top-16 z-40 w-full bg-gold px-3 py-1 text-center text-xs font-semibold text-ink">PREVIEW – mock data (backend not running)</div>}
          <Hero event={event} />
          <Ribbon />
          <About event={event} />
          <Experiences event={event} />
          <Programme event={event} />
          <Tickets event={event} />
          <Inclusions event={event} />
          <Rules event={event} />
          <Gallery event={event} />
          <Venue event={event} />
          <FAQ event={event} />
          <Footer event={event} />
          <StickyBook event={event} />
        </main>
      )}
    </>
  )
}
