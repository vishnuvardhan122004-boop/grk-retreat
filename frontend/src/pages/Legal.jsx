import { useParams } from 'react-router-dom'
import Navbar from '../components/Navbar'
import Footer from '../components/Footer'
import { ErrorState, Loading } from '../components/Status'
import { Placeholder } from '../components/Section'
import { useEvent } from '../hooks/useEvent'
import { isPlaceholder } from '../lib'

const kinds = { terms: ['Terms & conditions', 'terms_text'], privacy: ['Privacy policy', 'privacy_text'] }

export default function Legal({ notFound }) {
  const { kind } = useParams()
  const { event, loading, error } = useEvent()
  const meta = kinds[kind]
  return (
    <>
      <Navbar />
      <main className="mx-auto max-w-3xl px-5 pb-20 pt-32">
        {loading && <Loading />}
        {error && <ErrorState message={error} />}
        {(notFound || (event && !meta)) && <ErrorState message="Page not found." />}
        {event && meta && (
          <>
            <h1 className="text-4xl text-white">{meta[0]}</h1>
            {kind === 'terms' && <p className="mt-6 border border-gold/40 bg-coal p-4 text-white">All tickets are non-refundable.</p>}
            <div className="mt-8 whitespace-pre-line text-neutral-300">
              {!event[meta[1]] || isPlaceholder(event[meta[1]]) ? <Placeholder>Final text to be supplied by the organiser</Placeholder> : event[meta[1]]}
            </div>
          </>
        )}
      </main>
      {event && <Footer event={event} />}
    </>
  )
}
