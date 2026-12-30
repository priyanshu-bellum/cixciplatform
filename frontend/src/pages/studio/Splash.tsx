import { useEffect, useState } from 'react'

const WORD = 'Studio'

/** The way in: the house lights go down, one lamp comes up, the name sets, the room opens. */
export default function Splash({ company, onDone }: { company: string; onDone: () => void }) {
  const [leaving, setLeaving] = useState(false)

  useEffect(() => {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const leave = window.setTimeout(() => setLeaving(true), reduced ? 500 : 2300)
    const done = window.setTimeout(onDone, reduced ? 800 : 3000)
    return () => { window.clearTimeout(leave); window.clearTimeout(done) }
  }, [onDone])

  return (
    <div className={`st-splash${leaving ? ' is-leaving' : ''}`} onClick={onDone} role="presentation">
      <div className="st-splash-lamp" aria-hidden="true" />
      <div className="st-splash-floor" aria-hidden="true" />
      <div className="st-splash-mark">
        <h1 aria-label={WORD}>
          {WORD.split('').map((letter, index) => (
            <span key={index} aria-hidden="true" style={{ animationDelay: `${420 + index * 70}ms` }}>{letter}</span>
          ))}
        </h1>
        <p>{company ? `Marketing for ${company}` : 'Marketing for your store'}</p>
      </div>
      <span className="st-splash-skip">Click to skip</span>
    </div>
  )
}
