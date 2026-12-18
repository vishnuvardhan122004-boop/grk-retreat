import { useEffect, useState } from 'react'

export default function Countdown({ to }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  const diff = Math.max(new Date(to) - now, 0)
  const parts = [
    ['Days', Math.floor(diff / 864e5)],
    ['Hours', Math.floor(diff / 36e5) % 24],
    ['Mins', Math.floor(diff / 6e4) % 60],
    ['Secs', Math.floor(diff / 1e3) % 60],
  ]
  return (
    <div className="flex gap-5 sm:gap-8" role="timer" aria-label="Countdown to event">
      {parts.map(([l, v]) => (
        <div key={l} className="text-center">
          <div className="font-display text-3xl tabular-nums text-white sm:text-4xl">{String(v).padStart(2, '0')}</div>
          <div className="mt-1 text-[10px] uppercase tracking-[0.25em] text-neutral-400">{l}</div>
        </div>
      ))}
    </div>
  )
}
