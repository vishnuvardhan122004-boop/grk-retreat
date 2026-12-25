import { useState } from 'react'
import { Check, Copy, Download } from 'lucide-react'
import { inr } from '../lib'

// UPI apps limit payments made from a QR image picked out of the gallery to Rs 2,000 for personal UPI IDs.
const GALLERY_QR_LIMIT = 2000

// There is deliberately no upi:// "open my app" button here. PhonePe and other apps decline payments opened from
// a website link when the payee is a personal UPI ID ("declined for security reasons"). Paying the same
// UPI ID by typing it, or by scanning the QR, is allowed. On iPhone, upi:// links can also open WhatsApp.
const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

export default function UpiPay({ upi, amount, reference, qrTick }) {
  const [copied, setCopied] = useState(null)
  const [note, setNote] = useState(null)
  const plainAmount = String(Number(amount))

  async function copy(key, value) {
    setNote(null)
    try {
      await navigator.clipboard.writeText(value)
      setCopied(key)
      setTimeout(() => setCopied(null), 2500)
    } catch { setNote('Could not copy. Press and hold the text to copy it.') }
  }

  // Cross-origin <a download> is ignored by browsers, so fetch the QR and save the blob.
  async function saveQr() {
    setNote(null)
    try {
      const res = await fetch(upi.qr_url)
      if (!res.ok) throw new Error('qr')
      const blob = await res.blob()
      const file = new File([blob], `pay-${reference}.png`, { type: 'image/png' })
      // iPhone downloads go to Files, where UPI apps can't pick them. The share sheet has "Save Image" (Photos).
      if (isIOS && navigator.canShare?.({ files: [file] })) {
        setNote('Choose Save Image. Then in your UPI app, tap Scan and pick it from your photos.')
        await navigator.share({ files: [file] })
        return
      }
      const url = URL.createObjectURL(blob)
      const a = Object.assign(document.createElement('a'), { href: url, download: file.name })
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 2000)
      setNote('QR saved. In your UPI app, tap Scan, then choose it from your gallery.')
    } catch (e) {
      if (e.name === 'AbortError') return setNote(null) // guest closed the share sheet
      setNote('Could not save the QR. Take a screenshot of it instead.')
    }
  }

  const field = (key, label, value, shown) => (
    <div className="mt-2 flex items-center justify-between gap-3 border border-white/15 bg-ink p-3">
      <div className="min-w-0">
        <p className="text-xs text-neutral-500">{label}</p>
        <p className="select-all break-all font-mono text-white">{shown}</p>
      </div>
      <button type="button" onClick={() => copy(key, value)} aria-label={`Copy ${label}`}
        className="btn btn-gold shrink-0 !min-h-[44px] !px-4 !tracking-normal">
        {copied === key ? <><Check size={16} />Copied</> : <><Copy size={16} />Copy</>}
      </button>
    </div>
  )

  return (
    <div className="space-y-4">
      <section className="border border-gold/40 bg-coal p-5">
        <h2 className="text-xl text-white">Pay on this phone</h2>
        <ol className="mt-3 list-decimal space-y-4 pl-5 text-sm text-neutral-300">
          <li>Copy the UPI ID.{field('id', 'UPI ID', upi.upi_id, upi.upi_id)}</li>
          <li>Open PhonePe, Google Pay, Paytm or any UPI app. Choose to pay a <strong className="text-white">UPI ID</strong> and paste it.</li>
          <li>Pay exactly this amount.{field('amount', 'Amount', plainAmount, inr(amount))}</li>
          <li>Come back to this page and tap <strong className="text-white">I have paid</strong>.</li>
        </ol>
      </section>
      <section className="flex flex-col items-center gap-3 border border-white/15 p-5 text-center">
        <h2 className="text-xl text-white">Or scan the QR</h2>
        <p className="text-sm text-neutral-400">Scan it from another phone. The amount is filled in for you.</p>
        <img src={`${upi.qr_url}&t=${qrTick}`} alt="UPI QR code to pay" className="h-56 w-56 bg-white p-2" />
        {Number(amount) <= GALLERY_QR_LIMIT && (
          <button type="button" onClick={saveQr} className="btn btn-line !min-h-[44px]"><Download size={16} />Save QR</button>
        )}
      </section>
      <p role="status" className="text-sm text-gold empty:hidden">{note}</p>
    </div>
  )
}
