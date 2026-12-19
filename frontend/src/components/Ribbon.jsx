const TEXT = ["NEW YEAR'S EVE", '31 DEC 2026', 'DJ LIVE', 'UNLIMITED FOOD', 'FIRE CAMP', 'CRACKER SHOW', 'WELCOME 2027']
export default function Ribbon() {
  const row = TEXT.flatMap((t) => [t, '✦'])
  return (
    <div className="overflow-hidden border-y border-gold/30 bg-coal py-3" aria-hidden>
      <div className="marquee">
        {[0, 1].map((k) => (
          <div key={k} className="flex shrink-0 items-center gap-8 pr-8 text-sm font-semibold tracking-[0.3em] text-gold">
            {row.map((t, i) => <span key={i}>{t}</span>)}
          </div>
        ))}
      </div>
    </div>
  )
}
