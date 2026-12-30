import { useEffect, useRef, useState } from 'react'
import { cutOut } from './editor/engine'

const WORD = 'Studio'

/** The buyer's own product, standing in the light. A plain backdrop is cleared so the product
 *  stands by itself; a photo with a scene behind it is shown as it is. */
function Hero({ image }: { image: HTMLImageElement }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const node = canvas.current
    const ctx = node?.getContext('2d')
    if (!node || !ctx) return
    const scale = Math.min(1, 720 / Math.max(image.naturalWidth, image.naturalHeight))
    node.width = Math.max(1, Math.round(image.naturalWidth * scale))
    node.height = Math.max(1, Math.round(image.naturalHeight * scale))
    let source: CanvasImageSource = image
    try { source = cutOut(image, `splash:${image.src}`) } catch { /* shown with its backdrop */ }
    ctx.drawImage(source, 0, 0, node.width, node.height)
  }, [image])
  return <canvas ref={canvas} className="st-splash-hero" aria-hidden="true" />
}

/** The way in: the house lights go down, one lamp comes up, the name sets, the buyer's product
 *  steps into the light, the room opens. The whole of it plays on the first visit of the day
 *  (`full`); later visits get the short version. The room opens once it is ready behind the
 *  curtain (`ready`), within a limit. The lamp itself is drawn by the studio frame, because it
 *  stays on after the splash is gone. */
export default function Splash({ company, full, ready, hero, onLeaving, onDone }: {
  company: string; full: boolean; ready: boolean; hero: HTMLImageElement | null
  onLeaving: () => void; onDone: () => void
}) {
  const [leaving, setLeaving] = useState(false)
  const [started] = useState(() => performance.now())
  const heroAt = useRef<number | null>(null)
  const [reduced] = useState(() => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
  // The product follows the name; it does not land on top of letters that are still rising.
  const nameSet = full && !reduced ? 1500 : 0
  const [onStage, setOnStage] = useState<HTMLImageElement | null>(null)
  useEffect(() => {
    if (!hero || leaving) return
    const timer = window.setTimeout(() => setOnStage(hero), Math.max(0, nameSet - (performance.now() - started)))
    return () => window.clearTimeout(timer)
  }, [hero, leaving, nameSet, started])

  // Open when the least time has passed and the room is ready; never wait past the limit.
  useEffect(() => {
    if (leaving) return
    const least = reduced ? 400 : full ? 2900 : 350
    const limit = least + (full ? 2000 : 900)
    const passed = performance.now() - started
    if (hero && heroAt.current === null) heroAt.current = Math.max(passed, nameSet)
    // On the full splash a product that arrived gets a moment in the light before the curtain opens.
    const wanted = ready ? Math.max(least, full && heroAt.current !== null ? heroAt.current + 1300 : 0) : limit
    const timer = window.setTimeout(() => setLeaving(true), Math.max(0, Math.min(wanted, limit) - passed))
    return () => window.clearTimeout(timer)
  }, [ready, hero, full, reduced, started, leaving, nameSet])

  useEffect(() => {
    if (!leaving) return
    onLeaving()
    const timer = window.setTimeout(onDone, reduced ? 250 : full ? 700 : 500)
    return () => window.clearTimeout(timer)
  }, [leaving, reduced, full, onLeaving, onDone])

  return (
    <div className={`st-splash${full ? '' : ' is-short'}${leaving ? ' is-leaving' : ''}`} onClick={onDone} role="presentation">
      <div className="st-splash-floor" aria-hidden="true" />
      <div className={`st-splash-mark${onStage ? ' has-hero' : ''}`}>
        <h1 aria-label={WORD}>
          {WORD.split('').map((letter, index) => (
            <span key={index} aria-hidden="true" style={{ animationDelay: `${420 + index * 70}ms` }}>{letter}</span>
          ))}
        </h1>
        <p>{company ? `Marketing for ${company}` : 'Marketing for your store'}</p>
      </div>
      {onStage && <Hero image={onStage} />}
      {full && <span className="st-splash-skip">Click to skip</span>}
    </div>
  )
}
