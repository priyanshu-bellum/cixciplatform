import { useRef, useState } from 'react'
import Box from '@mui/material/Box'

const ZOOM = 2.5

/** Mouse and trackpad only: on touch screens the image swipes instead. */
const canHover = () => typeof window !== 'undefined' && window.matchMedia('(hover: hover) and (pointer: fine)').matches

/**
 * Product image that magnifies under the pointer, as on shop sites (TASK-094).
 * `src` is the shown size; `zoomSrc` (the original) is fetched on the first hover and swapped
 * in once loaded, so the magnified view stays sharp. Fills its parent (position: relative).
 */
export default function ImageZoom({ src, zoomSrc, alt }: { src: string; zoomSrc: string; alt: string }) {
  const frameRef = useRef<HTMLDivElement>(null)
  const imageRef = useRef<HTMLImageElement>(null)
  const [zoomed, setZoomed] = useState(false)
  const [origin, setOrigin] = useState('50% 50%')
  // The sharp file is used only after it has loaded, so the image never flashes empty.
  const [sharp, setSharp] = useState<string | null>(null)
  const [enabled] = useState(canHover)

  // The pointer as a share of the image's unscaled box (offset sizes ignore the zoom transform).
  const follow = (clientX: number, clientY: number) => {
    const frame = frameRef.current?.getBoundingClientRect()
    const image = imageRef.current
    if (!frame || !image || !image.offsetWidth || !image.offsetHeight) return
    const x = Math.min(100, Math.max(0, ((clientX - frame.left - image.offsetLeft) / image.offsetWidth) * 100))
    const y = Math.min(100, Math.max(0, ((clientY - frame.top - image.offsetTop) / image.offsetHeight) * 100))
    setOrigin(`${x}% ${y}%`)
  }

  const start = (clientX: number, clientY: number) => {
    if (!enabled) return
    follow(clientX, clientY)
    setZoomed(true)
    if (sharp !== zoomSrc && zoomSrc !== src) {
      const loader = new Image()
      loader.onload = () => setSharp(zoomSrc)
      loader.src = zoomSrc
    }
  }

  return (
    <Box
      ref={frameRef}
      onMouseEnter={e => start(e.clientX, e.clientY)}
      onMouseMove={e => { if (zoomed) follow(e.clientX, e.clientY) }}
      onMouseLeave={() => setZoomed(false)}
      sx={{
        position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center',
        overflow: 'hidden', cursor: enabled ? (zoomed ? 'crosshair' : 'zoom-in') : 'default',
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
          transform: zoomed ? `scale(${ZOOM})` : 'scale(1)',
          transition: 'transform .25s ease-out',
          willChange: 'transform',
          '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
        }}
      />
    </Box>
  )
}
