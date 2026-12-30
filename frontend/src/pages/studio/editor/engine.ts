// The studio's image editor document and its canvas renderer. A document is plain JSON so a
// saved image can be opened and changed again.

export type Background =
  | { type: 'solid'; a: string }
  | { type: 'linear'; a: string; b: string; angle: number }
  | { type: 'spot'; a: string; b: string }

interface LayerBase {
  id: string; x: number; y: number; rot: number; opacity: number; locked?: boolean; hidden?: boolean
  zoom?: number           // drawn larger or smaller around its center; set only for a video frame, never saved
}

export interface ImageLayer extends LayerBase {
  type: 'image'
  media: string           // media asset id; pixels come from loadStudioImage
  w: number; h: number
  flip: boolean
  shadow: number          // 0..1
  brightness: number; contrast: number; saturate: number   // 100 = unchanged
  radius: number
  knockout: boolean       // drop a plain background that touches the edges
  tolerance: number
  gray?: number           // 0..100, black and white
  blur?: number           // px
  reflect?: number        // 0..1, a fading mirror image under the picture
}

export interface TextLayer extends LayerBase {
  type: 'text'
  text: string
  font: FontKey
  size: number; weight: number
  color: string
  align: 'left' | 'center' | 'right'
  width: number           // wrap width
  lineHeight: number
  spacing: number
  plate: string | null    // filled shape behind the text
  platePad: number
  plateRadius: number
  upper?: boolean
  shadow?: number         // 0..1
  stroke?: string | null  // outline color
  strokeWidth?: number
}

export interface ShapeLayer extends LayerBase {
  type: 'shape'
  shape: 'rect' | 'circle' | 'burst'
  w: number; h: number
  fill: string
  radius: number
  stroke: string | null
  strokeWidth: number
}

export type Layer = ImageLayer | TextLayer | ShapeLayer
export interface Doc {
  v: 1; w: number; h: number; bg: Background; layers: Layer[]
  motion?: { key: string; seconds: number }   // how the design last moved as a video
}

export type FontKey = 'display' | 'sans' | 'serif' | 'mono'
export const FONTS: Record<FontKey, { label: string; css: string }> = {
  display: { label: 'Bricolage', css: "'Bricolage Grotesque', 'Segoe UI', sans-serif" },
  sans: { label: 'Instrument', css: "'Instrument Sans', 'Segoe UI', sans-serif" },
  serif: { label: 'Fraunces', css: "'Fraunces', Georgia, serif" },
  mono: { label: 'Mono', css: "'JetBrains Mono', ui-monospace, monospace" },
}

export const SIZES: { key: string; label: string; hint: string; w: number; h: number }[] = [
  { key: 'square', label: 'Square', hint: 'Feed post', w: 1080, h: 1080 },
  { key: 'portrait', label: 'Portrait', hint: 'Instagram feed', w: 1080, h: 1350 },
  { key: 'story', label: 'Story', hint: 'Full screen', w: 1080, h: 1920 },
  { key: 'landscape', label: 'Landscape', hint: 'Facebook, LinkedIn', w: 1200, h: 628 },
]

let counter = 0
export const newId = () => `l${Date.now().toString(36)}${(counter++).toString(36)}`

export const imageLayer = (media: string, w: number, h: number, patch: Partial<ImageLayer> = {}): ImageLayer => ({
  id: newId(), type: 'image', media, x: 0, y: 0, w, h, rot: 0, opacity: 1, flip: false, shadow: 0.35,
  brightness: 100, contrast: 100, saturate: 100, radius: 0, knockout: false, tolerance: 28, ...patch,
})

export const textLayer = (text: string, patch: Partial<TextLayer> = {}): TextLayer => ({
  id: newId(), type: 'text', text, x: 0, y: 0, rot: 0, opacity: 1, font: 'display', size: 72, weight: 700,
  color: '#ffffff', align: 'left', width: 800, lineHeight: 1.05, spacing: 0, plate: null, platePad: 22, plateRadius: 18, ...patch,
})

export const shapeLayer = (patch: Partial<ShapeLayer> = {}): ShapeLayer => ({
  id: newId(), type: 'shape', shape: 'rect', x: 0, y: 0, w: 300, h: 300, rot: 0, opacity: 1, fill: '#ffffff',
  radius: 0, stroke: null, strokeWidth: 0, ...patch,
})

// ── Measuring ────────────────────────────────────────────────────────────────

let scratch: CanvasRenderingContext2D | null = null
const measurer = () => {
  if (!scratch) scratch = document.createElement('canvas').getContext('2d')
  return scratch as CanvasRenderingContext2D
}

const shown = (layer: TextLayer) => (layer.upper ? layer.text.toUpperCase() : layer.text)
const fontOf = (layer: TextLayer) => `${layer.weight} ${layer.size}px ${FONTS[layer.font].css}`

const applySpacing = (ctx: CanvasRenderingContext2D, layer: TextLayer) => {
  // letterSpacing on canvas is not in every browser; where it is missing the text is simply unspaced.
  (ctx as unknown as { letterSpacing: string }).letterSpacing = `${layer.spacing}px`
}

interface Measured { lines: string[]; w: number; h: number }
const measured = new Map<string, Measured>()
const measureKey = (layer: TextLayer) =>
  [shown(layer), layer.font, layer.size, layer.weight, layer.width, layer.lineHeight, layer.spacing, layer.plate ? layer.platePad : -1].join('\u0001')

const measure = (layer: TextLayer): Measured => {
  const key = measureKey(layer)
  const known = measured.get(key)
  if (known) return known
  const ctx = measurer()
  ctx.font = fontOf(layer)
  applySpacing(ctx, layer)
  const lines = wrapLines(layer)
  const widest = Math.max(1, ...lines.map(line => ctx.measureText(line).width))
  const pad = layer.plate ? layer.platePad * 2 : 0
  const result = { lines, w: Math.min(Math.max(widest, 40), layer.width) + pad, h: lines.length * layer.size * layer.lineHeight + pad }
  if (measured.size > 400) measured.clear()
  measured.set(key, result)
  return result
}

/** Typefaces arrive after the first paint; sizes measured before that are thrown away. */
export const forgetTextSizes = () => measured.clear()

export const wrapText = (layer: TextLayer): string[] => measure(layer).lines

const wrapLines = (layer: TextLayer): string[] => {
  const ctx = measurer()
  ctx.font = fontOf(layer)
  applySpacing(ctx, layer)
  const lines: string[] = []
  for (const paragraph of shown(layer).split('\n')) {
    let line = ''
    for (const word of paragraph.split(/\s+/)) {
      const next = line ? `${line} ${word}` : word
      if (line && ctx.measureText(next).width > layer.width) {
        lines.push(line)
        line = word
      } else line = next
    }
    lines.push(line)
  }
  return lines
}

/** Box of a layer around its center, before rotation. */
export const layerSize = (layer: Layer): { w: number; h: number } => {
  if (layer.type !== 'text') return { w: layer.w, h: layer.h }
  const { w, h } = measure(layer)
  return { w, h }
}

// A small see-through map per picture: is there anything at this spot of it?
const alphaMaps = new Map<string, { w: number; h: number; a: Uint8ClampedArray } | null>()
const solidAt = (layer: ImageLayer, images: ImageSource, fx: number, fy: number) => {
  const image = images(layer.media)
  if (!image) return true
  const key = `${layer.media}:${layer.knockout ? layer.tolerance : 'x'}`
  let map = alphaMaps.get(key)
  if (map === undefined) {
    try {
      const source: CanvasImageSource = layer.knockout ? knockOut(image, key, layer.tolerance) : image
      const w = 96, h = Math.max(1, Math.round((96 * image.naturalHeight) / (image.naturalWidth || 1)))
      const canvas = document.createElement('canvas')
      canvas.width = w
      canvas.height = h
      const ctx = canvas.getContext('2d', { willReadFrequently: true }) as CanvasRenderingContext2D
      ctx.drawImage(source, 0, 0, w, h)
      const data = ctx.getImageData(0, 0, w, h).data
      const a = new Uint8ClampedArray(w * h)
      for (let i = 0; i < a.length; i++) a[i] = data[i * 4 + 3]
      map = { w, h, a }
    } catch {
      map = null
    }
    if (alphaMaps.size > 40) alphaMaps.clear()
    alphaMaps.set(key, map)
  }
  if (!map) return true
  const x = Math.min(map.w - 1, Math.max(0, Math.floor(fx * map.w))), y = Math.min(map.h - 1, Math.max(0, Math.floor(fy * map.h)))
  // A little reach around thin shapes: any solid pixel next to the spot counts.
  for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
    const nx = x + dx, ny = y + dy
    if (nx >= 0 && ny >= 0 && nx < map.w && ny < map.h && map.a[ny * map.w + nx] > 24) return true
  }
  return false
}

/** Every layer under the point, topmost first. */
export const hitTestAll = (doc: Doc, px: number, py: number, images?: ImageSource): Layer[] => {
  const found: Layer[] = []
  let rest: Doc = doc
  for (;;) {
    const hit = hitTest(rest, px, py, images)
    if (!hit) return found
    found.push(hit)
    rest = { ...rest, layers: rest.layers.slice(0, rest.layers.indexOf(hit)) }
  }
}

/** The topmost layer at the point. With `images`, a picture counts only where it is not see-through;
 *  if the point is over nothing solid, the topmost box there is taken instead. */
export const hitTest = (doc: Doc, px: number, py: number, images?: ImageSource): Layer | null => {
  let boxOnly: Layer | null = null
  for (let index = doc.layers.length - 1; index >= 0; index--) {
    const layer = doc.layers[index]
    if (layer.locked || layer.hidden) continue
    const { w, h } = layerSize(layer)
    const angle = (-layer.rot * Math.PI) / 180
    const dx = px - layer.x, dy = py - layer.y
    const lx = dx * Math.cos(angle) - dy * Math.sin(angle)
    const ly = dx * Math.sin(angle) + dy * Math.cos(angle)
    if (Math.abs(lx) > w / 2 + 6 || Math.abs(ly) > h / 2 + 6) continue
    if (images && layer.type === 'image' && layer.radius === 0) {
      const fx = (layer.flip ? -lx : lx) / w + 0.5, fy = ly / h + 0.5
      if (!solidAt(layer, images, fx, fy)) { boxOnly = boxOnly ?? layer; continue }
    }
    return layer
  }
  return boxOnly
}

// ── Background knock-out ─────────────────────────────────────────────────────

const cutouts = new Map<string, HTMLCanvasElement>()

/** Product photos on a plain backdrop: clear the backdrop by flooding in from the edges.
 *  The backdrop color is the most common color along the border, so a product that touches one
 *  corner does not throw it off; pixels on the cut edge keep part of their strength so the
 *  outline is not jagged. */
const knockOut = (image: HTMLImageElement, key: string, tolerance: number): HTMLCanvasElement => {
  const cached = cutouts.get(key)
  if (cached) return cached
  const scale = Math.min(1, 1400 / Math.max(image.naturalWidth, image.naturalHeight))
  const w = Math.max(1, Math.round(image.naturalWidth * scale)), h = Math.max(1, Math.round(image.naturalHeight * scale))
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { willReadFrequently: true }) as CanvasRenderingContext2D
  ctx.drawImage(image, 0, 0, w, h)
  const data = ctx.getImageData(0, 0, w, h)
  const px = data.data

  // Most common border color, in coarse buckets.
  const buckets = new Map<number, { n: number; r: number; g: number; b: number }>()
  const sample = (x: number, y: number) => {
    const i = (y * w + x) * 4
    if (px[i + 3] < 8) return
    const bucket = ((px[i] >> 4) << 8) | ((px[i + 1] >> 4) << 4) | (px[i + 2] >> 4)
    const entry = buckets.get(bucket) ?? { n: 0, r: 0, g: 0, b: 0 }
    entry.n += 1; entry.r += px[i]; entry.g += px[i + 1]; entry.b += px[i + 2]
    buckets.set(bucket, entry)
  }
  const stride = Math.max(1, Math.floor(Math.max(w, h) / 400))
  for (let x = 0; x < w; x += stride) { sample(x, 0); sample(x, h - 1) }
  for (let y = 0; y < h; y += stride) { sample(0, y); sample(w - 1, y) }
  let top = { n: 0, r: 255, g: 255, b: 255 }
  for (const entry of buckets.values()) if (entry.n > top.n) top = entry
  const r0 = top.n ? top.r / top.n : 255, g0 = top.n ? top.g / top.n : 255, b0 = top.n ? top.b / top.n : 255

  const limit = tolerance * tolerance * 3
  const soft = limit * 2.6
  const distance = (i: number) => {
    const dr = px[i] - r0, dg = px[i + 1] - g0, db = px[i + 2] - b0
    return dr * dr + dg * dg + db * db
  }
  const seen = new Uint8Array(w * h)   // 1 = cleared backdrop, 2 = kept
  const stack: number[] = []
  const edge: number[] = []
  const push = (x: number, y: number) => {
    const at = y * w + x
    if (seen[at]) return
    const i = at * 4
    if (px[i + 3] > 8 && distance(i) > limit) {
      seen[at] = 2
      edge.push(at)
      return
    }
    seen[at] = 1
    px[i + 3] = 0
    stack.push(at)
  }
  for (let x = 0; x < w; x++) { push(x, 0); push(x, h - 1) }
  for (let y = 0; y < h; y++) { push(0, y); push(w - 1, y) }
  while (stack.length) {
    const at = stack.pop() as number
    const x = at % w, y = (at - x) / w
    if (x > 0) push(x - 1, y)
    if (x < w - 1) push(x + 1, y)
    if (y > 0) push(x, y - 1)
    if (y < h - 1) push(x, y + 1)
  }
  // Pixels where the flood stopped: the closer to the backdrop color, the more see-through.
  for (const at of edge) {
    const i = at * 4
    const d = distance(i)
    if (d < soft) px[i + 3] = Math.round(px[i + 3] * Math.min(1, Math.max(0.15, (d - limit) / (soft - limit))))
  }
  ctx.putImageData(data, 0, 0)
  if (cutouts.size > 24) cutouts.delete(cutouts.keys().next().value as string)
  cutouts.set(key, canvas)
  return canvas
}

/** A product photo without its plain backdrop, for showing the product by itself. */
export const cutOut = (image: HTMLImageElement, key: string): HTMLCanvasElement => knockOut(image, key, 28)

// ── Drawing ──────────────────────────────────────────────────────────────────

const roundRect = (ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, radius: number) => {
  const r = Math.max(0, Math.min(radius, w / 2, h / 2))
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

const paintBackground = (ctx: CanvasRenderingContext2D, doc: Doc) => {
  const { w, h, bg } = doc
  if (bg.type === 'solid') ctx.fillStyle = bg.a
  else if (bg.type === 'linear') {
    const angle = (bg.angle * Math.PI) / 180
    const dx = Math.cos(angle) * w / 2, dy = Math.sin(angle) * h / 2
    const gradient = ctx.createLinearGradient(w / 2 - dx, h / 2 - dy, w / 2 + dx, h / 2 + dy)
    gradient.addColorStop(0, bg.a)
    gradient.addColorStop(1, bg.b)
    ctx.fillStyle = gradient
  } else {
    // A lit stage: light pooled a little above the middle, falling off to the wall color.
    const gradient = ctx.createRadialGradient(w / 2, h * 0.42, 0, w / 2, h * 0.5, Math.max(w, h) * 0.75)
    gradient.addColorStop(0, bg.a)
    gradient.addColorStop(1, bg.b)
    ctx.fillStyle = gradient
  }
  ctx.fillRect(0, 0, w, h)
}

/** A fading mirror image below the picture, as on a glossy studio floor. */
const mirrors = new Map<string, HTMLCanvasElement>()
const paintReflection = (ctx: CanvasRenderingContext2D, source: CanvasImageSource, layer: ImageLayer) => {
  const cw = Math.max(1, Math.round(Math.min(700, layer.w) / 20) * 20)
  const ch = Math.max(1, Math.round((cw * layer.h) / (layer.w || 1)))
  const key = [layer.media, layer.knockout ? layer.tolerance : 'x', cw, ch, layer.reflect].join(':')
  const ready = mirrors.get(key)
  if (ready) { ctx.drawImage(ready, -layer.w / 2, layer.h / 2 + 2, layer.w, layer.h); return }
  const mirror = document.createElement('canvas')
  mirror.width = cw
  mirror.height = ch
  const mctx = mirror.getContext('2d') as CanvasRenderingContext2D
  mctx.translate(0, ch)
  mctx.scale(1, -1)
  mctx.drawImage(source, 0, 0, cw, ch)
  mctx.setTransform(1, 0, 0, 1, 0, 0)
  mctx.globalCompositeOperation = 'destination-in'
  const fade = mctx.createLinearGradient(0, 0, 0, ch)
  fade.addColorStop(0, `rgba(0,0,0,${0.5 * (layer.reflect ?? 0)})`)
  fade.addColorStop(0.55, 'rgba(0,0,0,0)')
  mctx.fillStyle = fade
  mctx.fillRect(0, 0, cw, ch)
  if (mirrors.size > 16) mirrors.delete(mirrors.keys().next().value as string)
  mirrors.set(key, mirror)
  ctx.drawImage(mirror, -layer.w / 2, layer.h / 2 + 2, layer.w, layer.h)
}

const burstPath = (ctx: CanvasRenderingContext2D, w: number, h: number) => {
  const points = 16
  ctx.beginPath()
  for (let index = 0; index < points * 2; index++) {
    const angle = (Math.PI * index) / points - Math.PI / 2
    const reach = index % 2 === 0 ? 1 : 0.84
    const x = Math.cos(angle) * (w / 2) * reach, y = Math.sin(angle) * (h / 2) * reach
    if (index === 0) ctx.moveTo(x, y)
    else ctx.lineTo(x, y)
  }
  ctx.closePath()
}

export type ImageSource = (media: string) => HTMLImageElement | undefined

export const renderDoc = (ctx: CanvasRenderingContext2D, doc: Doc, images: ImageSource) => {
  ctx.save()
  ctx.clearRect(0, 0, doc.w, doc.h)
  paintBackground(ctx, doc)
  for (const layer of doc.layers) {
    if (layer.hidden || layer.zoom === 0 || layer.opacity <= 0) continue
    ctx.save()
    ctx.translate(layer.x, layer.y)
    ctx.rotate((layer.rot * Math.PI) / 180)
    if (layer.zoom !== undefined && layer.zoom !== 1) ctx.scale(layer.zoom, layer.zoom)
    ctx.globalAlpha = layer.opacity
    if (layer.type === 'image') {
      const image = images(layer.media)
      if (image) {
        const source: CanvasImageSource = layer.knockout ? knockOut(image, `${layer.media}:${layer.tolerance}`, layer.tolerance) : image
        if (layer.flip) ctx.scale(-1, 1)
        if ((layer.reflect ?? 0) > 0 && layer.radius === 0) paintReflection(ctx, source, layer)
        if (layer.shadow > 0) {
          ctx.shadowColor = `rgba(0,0,0,${0.55 * layer.shadow})`
          ctx.shadowBlur = 70 * layer.shadow
          ctx.shadowOffsetY = 36 * layer.shadow
        }
        const filters = []
        if (layer.brightness !== 100) filters.push(`brightness(${layer.brightness}%)`)
        if (layer.contrast !== 100) filters.push(`contrast(${layer.contrast}%)`)
        if (layer.saturate !== 100) filters.push(`saturate(${layer.saturate}%)`)
        if (layer.gray) filters.push(`grayscale(${layer.gray}%)`)
        if (layer.blur) filters.push(`blur(${layer.blur}px)`)
        if (filters.length) ctx.filter = filters.join(' ')
        if (layer.radius > 0) {
          roundRect(ctx, -layer.w / 2, -layer.h / 2, layer.w, layer.h, layer.radius)
          ctx.clip()
        }
        ctx.drawImage(source, -layer.w / 2, -layer.h / 2, layer.w, layer.h)
      }
    } else if (layer.type === 'shape') {
      if (layer.shape === 'circle') {
        ctx.beginPath()
        ctx.ellipse(0, 0, layer.w / 2, layer.h / 2, 0, 0, Math.PI * 2)
      } else if (layer.shape === 'burst') burstPath(ctx, layer.w, layer.h)
      else roundRect(ctx, -layer.w / 2, -layer.h / 2, layer.w, layer.h, layer.radius)
      ctx.fillStyle = layer.fill
      ctx.fill()
      if (layer.stroke && layer.strokeWidth > 0) {
        ctx.strokeStyle = layer.stroke
        ctx.lineWidth = layer.strokeWidth
        ctx.stroke()
      }
    } else {
      const { w, h, lines } = measure(layer)
      const pad = layer.plate ? layer.platePad : 0
      if (layer.plate) {
        roundRect(ctx, -w / 2, -h / 2, w, h, layer.plateRadius)
        ctx.fillStyle = layer.plate
        ctx.fill()
      }
      ctx.font = fontOf(layer)
      applySpacing(ctx, layer)
      ctx.fillStyle = layer.color
      ctx.textBaseline = 'middle'
      ctx.textAlign = layer.align
      const x = layer.align === 'left' ? -w / 2 + pad : layer.align === 'right' ? w / 2 - pad : 0
      const step = layer.size * layer.lineHeight
      const at = (index: number) => -h / 2 + pad + step * (index + 0.5)
      if ((layer.shadow ?? 0) > 0) {
        ctx.shadowColor = `rgba(0,0,0,${0.65 * (layer.shadow ?? 0)})`
        ctx.shadowBlur = layer.size * 0.35 * (layer.shadow ?? 0)
        ctx.shadowOffsetY = layer.size * 0.08 * (layer.shadow ?? 0)
      }
      if (layer.stroke && (layer.strokeWidth ?? 0) > 0) {
        ctx.lineJoin = 'round'
        ctx.strokeStyle = layer.stroke
        ctx.lineWidth = (layer.strokeWidth ?? 0) * 2
        lines.forEach((line, index) => ctx.strokeText(line, x, at(index)))
        ctx.shadowColor = 'transparent'
      }
      lines.forEach((line, index) => ctx.fillText(line, x, at(index)))
    }
    ctx.restore()
  }
  ctx.restore()
}

/** Fit a document to another size, keeping every layer's place relative to the frame. */
export const resizeDoc = (doc: Doc, w: number, h: number): Doc => {
  const scale = Math.min(w / doc.w, h / doc.h)
  return {
    ...doc, w, h,
    layers: doc.layers.map(layer => {
      const moved = { ...layer, x: (layer.x / doc.w) * w, y: (layer.y / doc.h) * h }
      if (moved.type === 'text') return { ...moved, size: Math.round(moved.size * scale), width: Math.min(Math.round(moved.width * scale), w * 0.92), platePad: Math.round(moved.platePad * scale) }
      return { ...moved, w: moved.w * scale, h: moved.h * scale }
    }),
  }
}

export const mediaIds = (doc: Doc) => [...new Set(doc.layers.flatMap(layer => layer.type === 'image' ? [layer.media] : []))]

export const isDoc = (value: unknown): value is Doc => {
  const doc = value as Doc
  return !!doc && doc.v === 1 && typeof doc.w === 'number' && typeof doc.h === 'number' && Array.isArray(doc.layers) && !!doc.bg
}
