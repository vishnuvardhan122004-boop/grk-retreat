import { Route, Routes } from 'react-router-dom'
import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import Home from './pages/Home'
import Booking from './pages/Booking'
import Confirmation from './pages/Confirmation'
import Legal from './pages/Legal'
import Staff from './pages/Staff'
import MyTickets from './pages/MyTickets'
import AdminConsole from './pages/AdminConsole'
import Counter from './pages/Counter'

function ScrollTop() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [pathname, hash])
  useEffect(() => {
    const priv = /^\/(console|staff|counter|booking|my-tickets)/.test(pathname)
    const m = document.querySelector('meta[name="robots"]')
    if (m) m.content = priv ? 'noindex,nofollow' : 'index,follow'
  }, [pathname])
  return null
}

export default function App() {
  return (
    <>
      <ScrollTop />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/book" element={<Booking />} />
        <Route path="/booking/:reference" element={<Confirmation />} />
        <Route path="/my-tickets" element={<MyTickets />} />
        <Route path="/staff" element={<Staff />} />
        <Route path="/counter" element={<Counter />} />
        <Route path="/console" element={<AdminConsole />} />
        <Route path="/legal/:kind" element={<Legal />} />
        <Route path="/contact" element={<Legal kind="contact" />} />
        <Route path="/terms" element={<Legal kind="terms" />} />
        <Route path="/privacy" element={<Legal kind="privacy" />} />
        <Route path="/refund-policy" element={<Legal kind="refund" />} />
        <Route path="*" element={<Legal notFound />} />
      </Routes>
    </>
  )
}
