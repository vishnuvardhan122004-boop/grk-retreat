export default function Section({ id, eyebrow, title, children, className = '' }) {
  return (
    <section id={id} className={`section scroll-mt-16 ${className}`}>
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      {title && <h2 className="mt-3 max-w-2xl text-3xl text-white sm:text-5xl">{title}</h2>}
      <div className="mt-10">{children}</div>
    </section>
  )
}

export function Placeholder({ children = 'To be confirmed by the organiser' }) {
  return <span className="border border-dashed border-gold/50 px-2 py-0.5 text-xs uppercase tracking-wider text-gold">{children}</span>
}

export function Img({ src, alt = '', className = '', position }) {
  return src ? <img src={src} alt={alt} loading="lazy" decoding="async" style={position ? { objectPosition: position } : undefined} className={`object-cover ${className}`} />
    : <div className={`bg-gradient-to-br from-ash to-coal ${className}`} aria-hidden />
}
