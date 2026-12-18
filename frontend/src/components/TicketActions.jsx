import { useState } from 'react'
import { Copy, Download, Share2 } from 'lucide-react'
import { makeTicketImage } from '../lib/ticketImage'

// Cross-origin <a download> is ignored by browsers, so we fetch the QR and save/share the blob ourselves.
export default function TicketActions({ booking }) {
  const [msg, setMsg] = useState(null)
  const link = `${window.location.origin}/booking/${booking.reference}?token=${new URLSearchParams(window.location.search).get('token') || ''}`
  const text = `My ${booking.event} tickets ${booking.serials} (${booking.quantity} guest${booking.quantity > 1 ? 's' : ''}). Open: ${link}`
  const flash = (m) => { setMsg(m); setTimeout(() => setMsg(null), 3500) }

  const image = async () => {
    const qr = await (await fetch(booking.qr_url)).blob()
    return new File([await makeTicketImage(booking, qr)], `${booking.serials || booking.reference}.png`, { type: 'image/png' })
  }

  async function download() {
    try {
      const f = await image()
      const url = URL.createObjectURL(f)
      const a = Object.assign(document.createElement('a'), { href: url, download: f.name })
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 2000)
      flash('Ticket image saved')
    } catch { flash('Could not download. Take a screenshot of the QR instead.') }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(link); flash('Link copied. Keep it: it reopens your tickets any time.') } catch { flash(link) }
  }

  async function share() {
    try {
      const file = await image()
      if (navigator.canShare?.({ files: [file] })) return await navigator.share({ files: [file], title: booking.event, text })
      if (navigator.share) return await navigator.share({ title: booking.event, text, url: link })
      window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, '_blank', 'noopener')
    } catch (e) { if (e.name !== 'AbortError') flash('Sharing failed. Use Copy link instead.') }
  }

  return (
    <div className="w-full">
      <div className="grid grid-cols-3 gap-2">
        <button className="btn btn-gold !min-h-[44px] !gap-1 !px-2 !text-xs" onClick={download}><Download size={16} />Download</button>
        <button className="btn btn-line !min-h-[44px] !gap-1 !px-2 !text-xs" onClick={share}><Share2 size={16} />Share</button>
        <button className="btn btn-line !min-h-[44px] !gap-1 !px-2 !text-xs" onClick={copy}><Copy size={16} />Copy link</button>
      </div>
      {msg && <p role="status" className="mt-3 break-all text-center text-sm text-gold">{msg}</p>}
    </div>
  )
}
