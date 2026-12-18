// Builds a shareable ticket picture (PNG) in the browser: event, serials, QR and guest count.
export async function makeTicketImage(b, qrBlob) {
  const W = 900, H = 1250
  const c = document.createElement('canvas')
  c.width = W; c.height = H
  const g = c.getContext('2d')
  g.fillStyle = '#0b0b0d'; g.fillRect(0, 0, W, H)
  g.strokeStyle = '#c9a45c'; g.lineWidth = 4; g.strokeRect(24, 24, W - 48, H - 48)
  g.textAlign = 'center'
  g.fillStyle = '#c9a45c'; g.font = '600 26px sans-serif'; g.fillText('ENTRY PASS', W / 2, 110)
  g.fillStyle = '#ffffff'; g.font = '600 52px serif'
  wrap(g, b.event, W / 2, 190, W - 160, 62)
  g.fillStyle = '#c9a45c'; g.font = '700 110px serif'; g.fillText(b.serials || b.reference, W / 2, 420)
  const img = await createImageBitmap(qrBlob)
  g.fillStyle = '#fff'; g.fillRect(190, 470, 520, 520)
  g.drawImage(img, 200, 480, 500, 500)
  g.fillStyle = '#ffffff'; g.font = '500 40px sans-serif'
  g.fillText(`${b.quantity} ${b.quantity > 1 ? 'guests' : 'guest'} · ${b.ticket_type}`, W / 2, 1060)
  g.fillStyle = '#9a9a9a'; g.font = '28px monospace'; g.fillText(`Booking ${b.reference}`, W / 2, 1110)
  g.font = '26px sans-serif'; g.fillText('Show this QR at the gate', W / 2, 1170)
  return new Promise((res) => c.toBlob(res, 'image/png'))
}

function wrap(g, text, x, y, max, lh) {
  const words = text.split(' ')
  let line = ''
  for (const w of words) {
    if (g.measureText(`${line} ${w}`.trim()).width > max && line) { g.fillText(line, x, y); line = w; y += lh } else line = `${line} ${w}`.trim()
  }
  g.fillText(line, x, y)
}
