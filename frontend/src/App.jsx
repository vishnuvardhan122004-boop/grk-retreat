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
        <Route path="*" element={<Legal notFound />} />
      </Routes>
    </>
  )
}
