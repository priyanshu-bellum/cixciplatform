// The studio's image editor document and its canvas renderer. A document is plain JSON so a
// saved image can be opened and changed again.

export type Background =
  | { type: 'solid'; a: string }
  | { type: 'linear'; a: string; b: string; angle: number }
  | { type: 'spot'; a: string; b: string }

interface LayerBase { id: string; x: number; y: number; rot: number; opacity: number; locked?: boolean; hidden?: boolean }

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
export interface Doc { v: 1; w: number; h: number; bg: Background; layers: Layer[] }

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

export const wrapText = (layer: TextLayer): string[] => {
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
  const ctx = measurer()
  ctx.font = fontOf(layer)
  applySpacing(ctx, layer)
  const lines = wrapText(layer)
  const widest = Math.max(1, ...lines.map(line => ctx.measureText(line).width))
  const pad = layer.plate ? layer.platePad * 2 : 0
  return { w: Math.min(Math.max(widest, 40), layer.width) + pad, h: lines.length * layer.size * layer.lineHeight + pad }
}

export const hitTest = (doc: Doc, px: number, py: number): Layer | null => {
  for (let index = doc.layers.length - 1; index >= 0; index--) {
    const layer = doc.layers[index]
    if (layer.locked || layer.hidden) continue
    const { w, h } = layerSize(layer)
    const angle = (-layer.rot * Math.PI) / 180
    const dx = px - layer.x, dy = py - layer.y
    const lx = dx * Math.cos(angle) - dy * Math.sin(angle)
    const ly = dx * Math.sin(angle) + dy * Math.cos(angle)
    if (Math.abs(lx) <= w / 2 + 6 && Math.abs(ly) <= h / 2 + 6) return layer
  }
  return null
}

// ── Background knock-out ─────────────────────────────────────────────────────

const cutouts = new Map<string, HTMLCanvasElement>()

/** Product photos on a plain backdrop: clear the backdrop by flooding in from the edges. */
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
  const r0 = px[0], g0 = px[1], b0 = px[2]
  const limit = tolerance * tolerance * 3
  const seen = new Uint8Array(w * h)
  const stack: number[] = []
  const push = (x: number, y: number) => {
    const at = y * w + x
    if (seen[at]) return
    seen[at] = 1
    const i = at * 4
    const dr = px[i] - r0, dg = px[i + 1] - g0, db = px[i + 2] - b0
    if (px[i + 3] > 8 && dr * dr + dg * dg + db * db > limit) return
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
  ctx.putImageData(data, 0, 0)
  if (cutouts.size > 24) cutouts.delete(cutouts.keys().next().value as string)
  cutouts.set(key, canvas)
  return canvas
}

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
const paintReflection = (ctx: CanvasRenderingContext2D, source: CanvasImageSource, layer: ImageLayer) => {
  const cw = Math.max(1, Math.round(Math.min(700, layer.w)))
  const ch = Math.max(1, Math.round((cw * layer.h) / (layer.w || 1)))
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
    if (layer.hidden) continue
    ctx.save()
    ctx.translate(layer.x, layer.y)
    ctx.rotate((layer.rot * Math.PI) / 180)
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
      const { w, h } = layerSize(layer)
      const lines = wrapText(layer)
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
