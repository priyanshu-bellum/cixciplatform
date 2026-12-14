import { useRef, useState } from 'react'
import Box from '@mui/material/Box'

const ZOOM = 2.5
const TILT = 6          // degrees at the frame's edge
const LIFT = 1.06       // the card grows a little as it rises off the page

/** Mouse and trackpad only: on touch screens the image swipes instead. */
const canHover = () => typeof window !== 'undefined' && window.matchMedia('(hover: hover) and (pointer: fine)').matches

/**
 * Product image that rises off the page on hover, as on shop sites (TASK-094): the image lifts out
 * of its frame as a card with a deep shadow, tilts toward the pointer with a light glare, and
 * magnifies the spot under the pointer. `src` is the shown size; `zoomSrc` (the original) is
 * fetched on the first hover and swapped in once loaded, so the magnified view stays sharp.
 * Fills its parent (position: relative); the parent must not clip it (overflow visible).
 */
export default function ImageZoom({ src, zoomSrc, alt }: { src: string; zoomSrc: string; alt: string }) {
  const frameRef = useRef<HTMLDivElement>(null)
  const imageRef = useRef<HTMLImageElement>(null)
  const [active, setActive] = useState(false)
  const [origin, setOrigin] = useState('50% 50%')        // zoom point, share of the image
  const [pointer, setPointer] = useState({ x: 50, y: 50 }) // tilt and glare, share of the frame
  // The sharp file is used only after it has loaded, so the image never flashes empty.
  const [sharp, setSharp] = useState<string | null>(null)
  const [enabled] = useState(canHover)

  // Offset sizes ignore transforms, so the lifted, tilted card does not skew the maths: the
  // unscaled frame is centred inside its transformed box.
  const follow = (clientX: number, clientY: number) => {
    const frame = frameRef.current
    const image = imageRef.current
    if (!frame || !image || !frame.offsetWidth || !image.offsetWidth || !image.offsetHeight) return
    const box = frame.getBoundingClientRect()
    const left = box.left + (box.width - frame.offsetWidth) / 2
    const top = box.top + (box.height - frame.offsetHeight) / 2
    const clamp = (value: number) => Math.min(100, Math.max(0, value))
    setPointer({ x: clamp(((clientX - left) / frame.offsetWidth) * 100), y: clamp(((clientY - top) / frame.offsetHeight) * 100) })
    const x = clamp(((clientX - left - image.offsetLeft) / image.offsetWidth) * 100)
    const y = clamp(((clientY - top - image.offsetTop) / image.offsetHeight) * 100)
    setOrigin(`${x}% ${y}%`)
  }

  const start = (clientX: number, clientY: number) => {
    if (!enabled) return
    follow(clientX, clientY)
    setActive(true)
    if (sharp !== zoomSrc && zoomSrc !== src) {
      const loader = new Image()
      loader.onload = () => setSharp(zoomSrc)
      loader.src = zoomSrc
    }
  }

  const tiltX = ((50 - pointer.y) / 50) * TILT   // pointer near the top tips the top edge back
  const tiltY = ((pointer.x - 50) / 50) * TILT
  const ease = 'cubic-bezier(.2, .8, .2, 1)'

  return (
    // The stage gives depth; the card inside rises toward the viewer, above the page around it.
    <Box sx={{ position: 'absolute', inset: 0, perspective: '1100px', zIndex: active ? 3 : 'auto' }}>
      <Box
        ref={frameRef}
        onMouseEnter={e => start(e.clientX, e.clientY)}
        onMouseMove={e => { if (active) follow(e.clientX, e.clientY) }}
        onMouseLeave={() => setActive(false)}
        sx={{
          position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center',
          overflow: 'hidden', borderRadius: '12px',
          cursor: enabled ? (active ? 'crosshair' : 'zoom-in') : 'default',
          bgcolor: active ? 'background.paper' : 'transparent',
          transform: active
            ? `translateZ(40px) rotateX(${tiltX}deg) rotateY(${tiltY}deg) scale(${LIFT})`
            : 'translateZ(0) rotateX(0deg) rotateY(0deg) scale(1)',
          boxShadow: active
            ? '0 34px 60px -18px rgba(15, 23, 42, .45), 0 18px 28px -14px rgba(15, 23, 42, .30)'
            : '0 0 0 0 rgba(15, 23, 42, 0)',
          transition: `transform .35s ${ease}, box-shadow .35s ${ease}, background-color .2s`,
          '@media (prefers-reduced-motion: reduce)': { transition: 'none', transform: 'none' },
        }}
      >
        <Box
          component="img"
          ref={imageRef}
          src={sharp === zoomSrc ? zoomSrc : src}
          alt={alt}
          draggable={false}
          sx={{
            maxWidth: '100%', maxHeight: '100%', objectFit: 'contain', p: 3, userSelect: 'none',
            transformOrigin: origin,
            transform: active ? `scale(${ZOOM})` : 'scale(1)',
            transition: `transform .3s ${ease}`,
            willChange: 'transform',
            '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
          }}
        />
        {/* Light glare that follows the pointer across the lifted card. */}
        <Box aria-hidden sx={{
          position: 'absolute', inset: 0, pointerEvents: 'none',
          background: `radial-gradient(circle at ${pointer.x}% ${pointer.y}%, rgba(255,255,255,.35), rgba(255,255,255,0) 55%)`,
          mixBlendMode: 'soft-light',
          opacity: active ? 1 : 0, transition: 'opacity .3s',
        }} />
      </Box>
    </Box>
  )
}
