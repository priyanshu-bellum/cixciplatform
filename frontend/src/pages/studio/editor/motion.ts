// How a finished design moves when it is made into a short video. A motion never changes the
// design: for each moment it gives a copy of the document with its layers shifted, faded or
// scaled, and the usual renderer draws that copy. Every motion ends on the design as it was made.
import { renderDoc } from './engine'
import type { Doc, ImageSource, Layer } from './engine'

export type MotionKey = 'rise' | 'pop' | 'float' | 'turns'

export const MOTIONS: { key: MotionKey; label: string; hint: string }[] = [
  { key: 'rise', label: 'Build up', hint: 'Each piece rises into place, one after another.' },
  { key: 'pop', label: 'Pop', hint: 'Pictures spring in, words slide in from the side.' },
  { key: 'float', label: 'Float', hint: 'Everything is there from the start and moves gently.' },
  { key: 'turns', label: 'One by one', hint: 'Each product steps forward in turn.' },
]
export const LENGTHS = [6, 10, 15]
export const isMotion = (value: unknown): value is MotionKey => MOTIONS.some(item => item.key === value)

const clamp = (value: number) => Math.min(1, Math.max(0, value))
const easeOut = (p: number) => 1 - (1 - p) ** 3
const easeInOut = (p: number) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2)
// Past the mark and back, like something landing.
const spring = (p: number) => 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2

/** A backdrop stays where it is: a locked layer, or a shape or photo that fills most of the frame. */
const isBackdrop = (layer: Layer, doc: Doc) =>
  !!layer.locked || (layer.type !== 'text' && layer.w * layer.h >= doc.w * doc.h * (layer.type === 'shape' ? 0.5 : 0.85))

interface Frame { doc: Doc; camera: number }

/** The design at `t` seconds of a `seconds` long video. */
export const motionFrame = (doc: Doc, key: MotionKey, t: number, seconds: number): Frame => {
  const movers = doc.layers.filter(layer => !layer.hidden && !isBackdrop(layer, doc))
  const pictures = movers.filter(layer => layer.type === 'image')
  // Pictures come in first, then the rest from the top of the frame down.
  const order = [...pictures, ...movers.filter(layer => layer.type !== 'image').sort((a, b) => a.y - b.y)]
  const intro = Math.min(seconds * 0.45, 3)
  const each = Math.min(0.7, intro)
  const gap = order.length > 1 ? (intro - each) / (order.length - 1) : 0
  const entered = (layer: Layer) => clamp((t - order.indexOf(layer) * gap) / each)
  const change = (alter: (layer: Layer) => Partial<Layer> | null): Doc => ({
    ...doc,
    layers: doc.layers.map(layer => {
      const patch = movers.includes(layer) ? alter(layer) : null
      return patch ? { ...layer, ...patch } as Layer : layer
    }),
  })
  const rise = (layer: Layer) => {
    const p = easeOut(entered(layer))
    return { opacity: layer.opacity * p, y: layer.y + (1 - p) * doc.h * 0.06 }
  }

  if (key === 'rise') return { doc: change(rise), camera: 1 + 0.04 * (t / seconds) }

  if (key === 'pop') {
    return {
      camera: 1,
      doc: change(layer => {
        const p = entered(layer)
        if (layer.type === 'text') {
          const side = layer.x > doc.w / 2 + 1 ? 1 : -1
          return { opacity: layer.opacity * easeOut(p), x: layer.x + (1 - easeOut(p)) * side * doc.w * 0.18 }
        }
        return { opacity: layer.opacity * clamp(p * 3), zoom: p <= 0 ? 0 : 0.6 + 0.4 * spring(p) }
      }),
    }
  }

  if (key === 'turns' && pictures.length === 1) {
    return {
      camera: 1,
      doc: change(layer => (layer.type === 'image' ? { zoom: 1 + 0.12 * easeInOut(clamp(t / (seconds - 1))) } : rise(layer))),
    }
  }

  if (key === 'turns' && pictures.length > 1) {
    // Each picture has the floor for an equal share of the time; the last second is the whole design.
    const share = (seconds - 1) / pictures.length
    const turn = Math.floor(t / share)
    const within = (t - turn * share) / share
    const lift = turn < pictures.length ? easeInOut(clamp(Math.min(within / 0.22, (1 - within) / 0.22))) : 0
    return {
      camera: 1,
      doc: change(layer => {
        if (layer.type !== 'image' || lift === 0) return null
        return layer === pictures[turn] ? { zoom: 1 + 0.14 * lift } : { opacity: layer.opacity * (1 - 0.65 * lift) }
      }),
    }
  }

  // Float (and One by one without pictures): whole waves fit the length, so the video loops cleanly.
  const waves = Math.max(1, Math.round(seconds / 4))
  return {
    camera: 1 + 0.03 * (1 - Math.cos((2 * Math.PI * t) / seconds)) / 2,
    doc: change(layer => {
      const swing = Math.sin((2 * Math.PI * waves * t) / seconds + movers.indexOf(layer) * 1.3)
      return layer.type === 'image' ? { y: layer.y + swing * doc.h * 0.012, rot: layer.rot + swing * 1.2 } : { y: layer.y + swing * doc.h * 0.004 }
    }),
  }
}

/** Draw one moment of the video. The context keeps the transform it came with. */
export const drawMotion = (ctx: CanvasRenderingContext2D, doc: Doc, images: ImageSource, key: MotionKey, t: number, seconds: number) => {
  const frame = motionFrame(doc, key, t, seconds)
  ctx.save()
  if (frame.camera !== 1) {
    ctx.translate(doc.w / 2, doc.h / 2)
    ctx.scale(frame.camera, frame.camera)
    ctx.translate(-doc.w / 2, -doc.h / 2)
  }
  renderDoc(ctx, frame.doc, images)
  ctx.restore()
}
