// The image editor: a product photo becomes a post image. Layers are moved, sized and turned on
// the canvas; everything else is set in the side panels. Saving writes a JPEG and the editable
// document; the product's own images are never changed.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { errorMessage, loadStudioImage, studioApi, studioImageNow } from '../api'
import type { StudioStatus } from '../api'
import type { Background, Doc, Layer } from '../editor/engine'
import { SIZES, forgetTextSizes, hitTest, hitTestAll, imageLayer, isDoc, layerSize, mediaIds, newId, renderDoc, resizeDoc, shapeLayer, textLayer } from '../editor/engine'
import { STUDIO_ACCENT, lookByKey } from '../editor/looks'
import { AddPanel, SettingsPanel } from '../editor/Panels'
import VideoMaker from '../editor/VideoMaker'
import type { SavedMotion } from '../editor/VideoMaker'
import type { Edge } from '../editor/Panels'
import { useImages } from '../editor/useImages'
import { Button, Icon, useToast } from '../ui'

type Drag =
  | { kind: 'move'; id: string; px: number; py: number; x: number; y: number; wasSelected: boolean; moved: boolean }
  | { kind: 'size'; id: string; start: number; layer: Layer }
  | { kind: 'turn'; id: string }

const blank = (w: number, h: number): Doc => ({ v: 1, w, h, bg: { type: 'spot', a: '#3b2f52', b: '#0f0b16' }, layers: [] })

export default function EditorView({ status }: { status: StudioStatus }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const assetId = params.get('asset')
  const productIds = params.get('products') ?? ''
  const frame = SIZES.find(item => item.key === params.get('size')) ?? SIZES[0]

  const [doc, setDocState] = useState<Doc | null>(null)
  const docRef = useRef<Doc | null>(null)
  const setDoc = useCallback((value: Doc | null) => { docRef.current = value; setDocState(value) }, [])
  const [steps, setSteps] = useState({ undo: 0, redo: 0 })
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [savedId, setSavedId] = useState<string | null>(assetId)
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [guides, setGuides] = useState({ x: false, y: false })
  const [safe, setSafe] = useState(false)
  const [filming, setFilming] = useState(false)
  const clipboard = useRef<Layer | null>(null)
  // While a layer is dragged the canvas is drawn at screen resolution, sharp again on release.
  const [live, setLive] = useState(false)
  const pending = useRef<{ x: number; y: number; shift: boolean } | null>(null)
  const frameId = useRef(0)
  const [scale, setScale] = useState(0.5)
  const past = useRef<Doc[]>([])
  const future = useRef<Doc[]>([])
  const lastKey = useRef({ key: '', at: 0 })
  const drag = useRef<Drag | null>(null)
  const stage = useRef<HTMLDivElement>(null)
  const overlay = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const textFocus = useRef<HTMLTextAreaElement>(null)

  const { data: existing } = useQuery({ queryKey: ['studio', 'asset', assetId], queryFn: () => studioApi.asset(assetId as string), enabled: !!assetId })
  const editIds = existing?.product_ids.join(',') ?? ''
  const ids = assetId ? editIds : productIds
  const { data: productData } = useQuery({
    queryKey: ['studio', 'products', 'ids', ids], queryFn: () => studioApi.products({ ids }), enabled: !!ids,
  })
  const { data: brand } = useQuery({ queryKey: ['studio', 'brand'], queryFn: studioApi.brand })
  const { data: assets } = useQuery({ queryKey: ['studio', 'assets'], queryFn: () => studioApi.assets() })
  const products = useMemo(() => {
    const rows = productData?.results ?? []
    const order = ids.split(',')
    return [...rows].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
  }, [productData, ids])
  const uploads = useMemo(() => (assets ?? []).filter(asset => asset.kind === 'upload' || asset.kind === 'logo'), [assets])
  const accent = brand?.brand_color || STUDIO_ACCENT
  const lead = products[0]
  // What each picture is, for the layer list.
  const names = useMemo(() => {
    const found: Record<string, string> = {}
    for (const product of products) for (const image of product.images) found[image.asset_id] = product.name
    for (const asset of assets ?? []) found[asset.media_asset] = asset.kind === 'logo' ? 'Logo' : asset.name || 'Uploaded image'
    return found
  }, [products, assets])
  const facts = useMemo(() => ({ name: lead?.name ?? '', device: lead?.devices[0] ?? '', msrp: lead?.msrp ?? null, brand: brand?.brand_name ?? '' }), [lead, brand])

  const logoInput = useCallback(async () => {
    const logo = (assets ?? []).find(asset => asset.id === brand?.logo_asset)
    return logo ? { media: logo.media_asset, w: logo.width, h: logo.height } : null
  }, [assets, brand])

  const buildLook = useCallback(async (key: string | null, w: number, h: number, media: string | null) => {
    let image = null
    if (media) {
      try {
        const pixels = await loadStudioImage(media)
        image = { media, w: pixels.naturalWidth, h: pixels.naturalHeight }
      } catch { /* the look is built without the image */ }
    }
    return lookByKey(key).build({ w, h, name: facts.name || 'Your product', brand: facts.brand, device: facts.device, msrp: null, accent, image, logo: await logoInput() })
  }, [facts, accent, logoInput])

  // First document: a saved design, the chosen look, or a blank canvas.
  const started = useRef(false)
  useEffect(() => {
    if (started.current || brand === undefined || assets === undefined) return
    if (assetId) {
      if (!existing) return
      started.current = true
      const design = isDoc(existing.design) ? existing.design : blank(existing.width || frame.w, existing.height || frame.h)
      // The design of a saved video opens as a new image; the video itself is never overwritten.
      void Promise.resolve().then(() => { setName(existing.name); setDoc(design); if (existing.is_video) setSavedId(null) })
      return
    }
    if (productIds && !productData) return
    started.current = true
    const look = params.get('look')
    const first = look ? buildLook(look, frame.w, frame.h, params.get('image') ?? lead?.images[0]?.asset_id ?? null) : Promise.resolve(blank(frame.w, frame.h))
    void first.then(async value => {
      let start = value
      const lead0 = value.layers.find(layer => layer.type === 'image' && layer.media === (params.get('image') ?? lead?.images[0]?.asset_id))
      const others = look && lead0?.type === 'image' ? products.slice(1).filter(product => product.images.length > 0) : []
      if (lead0?.type === 'image' && others.length) {
        const extra: Layer[] = []
        for (const [index, product] of others.entries()) {
          try {
            const pixels = await loadStudioImage(product.images[0].asset_id)
            const fit = Math.min((lead0.w * 0.86) / pixels.naturalWidth, (lead0.h * 0.86) / pixels.naturalHeight)
            const side = index % 2 === 0 ? 1 : -1, rank = Math.floor(index / 2) + 1
            extra.push(imageLayer(product.images[0].asset_id, pixels.naturalWidth * fit, pixels.naturalHeight * fit, {
              x: lead0.x + side * rank * value.w * 0.2, y: lead0.y + rank * value.h * 0.015, rot: lead0.rot + side * rank * 6, shadow: lead0.shadow,
            }))
          } catch { /* that product simply is not placed */ }
        }
        const at = value.layers.indexOf(lead0)
        start = { ...value, layers: [...value.layers.slice(0, at), ...extra.reverse(), ...value.layers.slice(at)] }
      }
      setName(lead ? (products.length > 1 ? `${lead.name} and ${products.length - 1} more` : lead.name) : 'Untitled image')
      setDoc(start)
    })
  }, [assetId, existing, brand, assets, productIds, productData, lead, products, params, frame, buildLook, setDoc])

  const { get, tick } = useImages(doc ? mediaIds(doc) : [])
  const selected = doc?.layers.find(layer => layer.id === selectedId) ?? null

  // ── History ────────────────────────────────────────────────────────────────
  const change = useCallback((next: Doc | ((current: Doc) => Doc), key = '') => {
    const current = docRef.current
    if (!current) return
    const value = typeof next === 'function' ? next(current) : next
    if (value === current) return
    const now = Date.now()
    // A slider or a drag is one step back, not a hundred.
    if (!key || lastKey.current.key !== key || now - lastKey.current.at > 900) {
      past.current = [...past.current.slice(-60), current]
      future.current = []
    }
    lastKey.current = { key, at: now }
    setDoc(value)
    setSteps({ undo: past.current.length, redo: 0 })
    setDirty(true)
  }, [setDoc])

  const undo = useCallback(() => {
    const current = docRef.current
    const previous = past.current.pop()
    if (!current || !previous) return
    future.current.push(current)
    lastKey.current = { key: '', at: 0 }
    setDoc(previous)
    setSteps({ undo: past.current.length, redo: future.current.length })
  }, [setDoc])
  const redo = useCallback(() => {
    const current = docRef.current
    const next = future.current.pop()
    if (!current || !next) return
    past.current.push(current)
    setDoc(next)
    setSteps({ undo: past.current.length, redo: future.current.length })
  }, [setDoc])

  const patchLayer = useCallback((id: string, patch: Partial<Layer>, key?: string) => {
    change(current => ({ ...current, layers: current.layers.map(layer => layer.id === id ? { ...layer, ...patch } as Layer : layer) }), key ? `${id}:${key}` : '')
  }, [change])

  const addLayer = useCallback((layer: Layer) => {
    change(current => {
      let x = layer.x || current.w / 2, y = layer.y || current.h / 2
      const step = Math.round(Math.min(current.w, current.h) * 0.045)
      for (let tries = 0; tries < 8 && current.layers.some(other => Math.abs(other.x - x) < 6 && Math.abs(other.y - y) < 6); tries++) { x += step; y += step }
      return { ...current, layers: [...current.layers, { ...layer, x, y }] }
    })
    setSelectedId(layer.id)
  }, [change])

  const removeMedia = useCallback((media: string) => {
    change(current => ({ ...current, layers: current.layers.filter(layer => !(layer.type === 'image' && layer.media === media)) }))
    setSelectedId(null)
  }, [change])

  const removeLayer = useCallback((id: string) => {
    change(current => ({ ...current, layers: current.layers.filter(layer => layer.id !== id) }))
    setSelectedId(null)
  }, [change])

  const duplicateLayer = useCallback((id: string) => {
    const copyId = newId()
    change(current => {
      const source = current.layers.find(layer => layer.id === id)
      return source ? { ...current, layers: [...current.layers, { ...source, id: copyId, x: source.x + 40, y: source.y + 40 }] } : current
    })
    setSelectedId(copyId)
  }, [change])

  const orderLayer = useCallback((id: string, direction: 1 | -1) => {
    change(current => {
      const layers = [...current.layers]
      const from = layers.findIndex(layer => layer.id === id)
      const to = from + direction
      if (from < 0 || to < 0 || to >= layers.length) return current
      ;[layers[from], layers[to]] = [layers[to], layers[from]]
      return { ...current, layers }
    })
  }, [change])

  // ── Adding ─────────────────────────────────────────────────────────────────
  // Pictures on their way to the canvas; their thumbnails show it until they land.
  const [arriving, setArriving] = useState<string[]>([])
  const addImage = useCallback(async (media: string) => {
    if (!docRef.current) return
    const place = (pixels: HTMLImageElement) => {
      const doc = docRef.current
      if (!doc) return
      const fit = Math.min((doc.w * 0.6) / pixels.naturalWidth, (doc.h * 0.6) / pixels.naturalHeight)
      addLayer(imageLayer(media, pixels.naturalWidth * fit, pixels.naturalHeight * fit))
    }
    // Fetched ahead by the panel in most cases: then it is on the canvas in the same frame.
    const here = studioImageNow(media)
    if (here) return place(here)
    setArriving(current => current.includes(media) ? current : [...current, media])
    try {
      place(await loadStudioImage(media))
    } catch {
      toast('That image could not be opened.', 'bad')
    } finally {
      setArriving(current => current.filter(id => id !== media))
    }
  }, [addLayer, toast])

  const addText = useCallback((text: string, kind: 'heading' | 'line' | 'label') => {
    const doc = docRef.current
    if (!doc) return
    const unit = Math.min(doc.w, doc.h)
    const dark = doc.bg.type !== 'solid' || doc.bg.a.toLowerCase() !== '#ffffff'
    const color = dark ? '#ffffff' : '#15101c'
    addLayer(kind === 'heading' ? textLayer(text, { size: Math.round(unit * 0.075), weight: 800, width: doc.w * 0.84, color, align: 'center' })
      : kind === 'line' ? textLayer(text, { font: 'sans', size: Math.round(unit * 0.036), weight: 400, width: doc.w * 0.8, color, align: 'center' })
        : textLayer(text, { font: 'sans', size: Math.round(unit * 0.034), weight: 600, width: doc.w * 0.6, color: '#15101c', plate: '#ffffff', plateRadius: 999, platePad: Math.round(unit * 0.02), align: 'center' }))
  }, [addLayer])

  const alignLayer = useCallback((id: string, edge: Edge) => {
    const current = docRef.current
    const layer = current?.layers.find(item => item.id === id)
    if (!current || !layer) return
    const { w, h } = layerSize(layer)
    const gap = Math.round(Math.min(current.w, current.h) * 0.05)
    patchLayer(id, edge === 'left' ? { x: gap + w / 2 } : edge === 'right' ? { x: current.w - gap - w / 2 } : edge === 'center' ? { x: current.w / 2 }
      : edge === 'top' ? { y: gap + h / 2 } : edge === 'bottom' ? { y: current.h - gap - h / 2 } : { y: current.h / 2 })
  }, [patchLayer])

  const paste = useCallback(() => {
    const source = clipboard.current
    if (!source) return
    const copy = { ...source, id: newId(), x: source.x + 40, y: source.y + 40, locked: false }
    clipboard.current = copy
    change(current => ({ ...current, layers: [...current.layers, copy] }))
    setSelectedId(copy.id)
  }, [change])

  const addShape = useCallback((shape: 'rect' | 'circle' | 'pill' | 'burst') => {
    const doc = docRef.current
    if (!doc) return
    const unit = Math.min(doc.w, doc.h)
    addLayer(shape === 'burst' ? shapeLayer({ shape: 'burst', w: unit * 0.28, h: unit * 0.28, fill: '#ffc857' }) : shape === 'circle' ? shapeLayer({ shape: 'circle', w: unit * 0.3, h: unit * 0.3, fill: accent })
      : shape === 'pill' ? shapeLayer({ w: unit * 0.4, h: unit * 0.1, radius: unit, fill: accent })
        : shapeLayer({ w: unit * 0.4, h: unit * 0.3, fill: accent }))
  }, [addLayer, accent])

  const upload = useCallback(async (file: File) => {
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('kind', 'upload')
      form.append('name', file.name.slice(0, 120))
      const asset = await studioApi.saveAsset(form)
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      await addImage(asset.media_asset)
    } catch (error) {
      toast(errorMessage(error, 'The image could not be uploaded.'), 'bad')
    } finally {
      setUploading(false)
    }
  }, [addImage, queryClient, toast])

  const applyLook = useCallback(async (key: string) => {
    const doc = docRef.current
    if (!doc) return
    const media = doc.layers.find(layer => layer.type === 'image' && lead?.images.some(image => image.asset_id === layer.media))
    const next = await buildLook(key, doc.w, doc.h, media?.type === 'image' ? media.media : lead?.images[0]?.asset_id ?? null)
    change(next)
    setSelectedId(null)
  }, [lead, buildLook, change])

  // ── Canvas ─────────────────────────────────────────────────────────────────
  useEffect(() => {
    const node = stage.current
    if (!node || !doc) return
    const measure = () => setScale(Math.max(0.05, Math.min((node.clientWidth - 48) / doc.w, (node.clientHeight - 68) / doc.h, 1)))
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [doc?.w, doc?.h]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const node = canvas.current
    const ctx = node?.getContext('2d')
    if (!node || !ctx || !doc) return
    const ratio = live ? 1 : Math.min(2, window.devicePixelRatio || 1)
    const width = Math.round(doc.w * scale * ratio), height = Math.round(doc.h * scale * ratio)
    if (node.width !== width) node.width = width
    if (node.height !== height) node.height = height
    ctx.setTransform(scale * ratio, 0, 0, scale * ratio, 0, 0)
    renderDoc(ctx, doc, get)
  }, [doc, scale, get, tick, live])

  // Typefaces load after the first paint; paint again when they are in.
  const [fontsReady, setFontsReady] = useState(0)
  useEffect(() => { void document.fonts?.ready.then(() => setFontsReady(1)) }, [])
  useEffect(() => { if (fontsReady && docRef.current) { forgetTextSizes(); setDoc({ ...docRef.current }) } }, [fontsReady, setDoc])

  const point = (event: React.PointerEvent) => {
    const box = (overlay.current as HTMLDivElement).getBoundingClientRect()
    return { x: (event.clientX - box.left) / scale, y: (event.clientY - box.top) / scale }
  }

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!doc || event.button !== 0) return
    const { x, y } = point(event)
    const handle = (event.target as HTMLElement).dataset.handle
    if (handle && selected) {
      drag.current = handle === 'turn' ? { kind: 'turn', id: selected.id }
        : { kind: 'size', id: selected.id, start: Math.hypot(x - selected.x, y - selected.y) || 1, layer: selected }
    } else {
      const hit = hitTest(doc, x, y, get)
      setSelectedId(hit?.id ?? null)
      drag.current = hit ? { kind: 'move', id: hit.id, px: x, py: y, x: hit.x, y: hit.y, wasSelected: hit.id === selectedId, moved: false } : null
    }
    // Keys (Delete, arrows) belong to the canvas from here on, whatever was focused before.
    event.currentTarget.focus({ preventScroll: true })
    if (drag.current) {
      event.currentTarget.setPointerCapture(event.pointerId)
      if (drag.current.kind !== 'move') setLive(true)
    }
  }

  // Pointer events can arrive several times per frame; the document changes once per frame.
  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!drag.current) return
    pending.current = { ...point(event), shift: event.shiftKey }
    if (!frameId.current) frameId.current = requestAnimationFrame(applyMove)
  }

  const applyMove = () => {
    frameId.current = 0
    const active = drag.current, at = pending.current, doc = docRef.current
    if (!active || !at || !doc) return
    const { x, y } = at
    if (active.kind === 'move') {
      if (!active.moved && Math.hypot(x - active.px, y - active.py) * scale < 3) return
      if (!active.moved) { active.moved = true; setLive(true) }
      let nx = active.x + x - active.px, ny = active.y + y - active.py
      const near = 9 / scale
      const snapX = Math.abs(nx - doc.w / 2) < near, snapY = Math.abs(ny - doc.h / 2) < near
      if (snapX) nx = doc.w / 2
      if (snapY) ny = doc.h / 2
      setGuides({ x: snapX, y: snapY })
      patchLayer(active.id, { x: nx, y: ny }, 'move')
    } else if (active.kind === 'size') {
      const layer = active.layer
      const factor = Math.max(0.05, Math.hypot(x - layer.x, y - layer.y) / active.start)
      if (layer.type === 'text') patchLayer(layer.id, { size: Math.max(10, Math.round(layer.size * factor)), width: Math.max(60, layer.width * factor) }, 'size')
      else patchLayer(layer.id, { w: Math.max(12, layer.w * factor), h: Math.max(12, layer.h * factor) }, 'size')
    } else {
      const layer = doc.layers.find(item => item.id === active.id)
      if (!layer) return
      let angle = (Math.atan2(y - layer.y, x - layer.x) * 180) / Math.PI + 90
      if (angle > 180) angle -= 360
      if (at.shift) angle = Math.round(angle / 15) * 15
      else for (const stop of [0, 90, -90, 180, -180]) if (Math.abs(angle - stop) < 4) angle = stop
      patchLayer(layer.id, { rot: Math.round(angle) }, 'turn')
    }
  }

  const onPointerUp = (event: React.PointerEvent<HTMLDivElement>) => {
    if (frameId.current) { cancelAnimationFrame(frameId.current); applyMove() }
    const active = drag.current
    // A second click on the selected layer, without moving it, reaches the one underneath.
    if (active?.kind === 'move' && !active.moved && active.wasSelected && docRef.current) {
      const { x, y } = point(event)
      const under = hitTestAll(docRef.current, x, y, get)
      const here = under.findIndex(layer => layer.id === active.id)
      if (under.length > 1 && here >= 0) setSelectedId(under[(here + 1) % under.length].id)
    }
    pending.current = null
    setLive(false)
    drag.current = null
    lastKey.current = { key: '', at: 0 }
    setGuides({ x: false, y: false })
  }

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      // Typing in a text box keeps its keys; a slider or checkbox that merely has focus does not.
      const field = target.closest('input, textarea, select, [contenteditable]') as HTMLInputElement | null
      if (field && !(field.tagName === 'INPUT' && ['range', 'checkbox', 'color', 'file'].includes(field.type) && (event.key === 'Delete' || event.key === 'Backspace'))) return
      const meta = event.ctrlKey || event.metaKey
      if (meta && event.key.toLowerCase() === 'z') { event.preventDefault(); (event.shiftKey ? redo : undo)(); return }
      if (meta && event.key.toLowerCase() === 'y') { event.preventDefault(); redo(); return }
      if (meta && event.key.toLowerCase() === 'v' && clipboard.current) { event.preventDefault(); paste(); return }
      if (!selected) return
      if (meta && event.key.toLowerCase() === 'd') { event.preventDefault(); duplicateLayer(selected.id); return }
      if (meta && event.key.toLowerCase() === 'c') { clipboard.current = selected; return }
      if (event.key === 'Delete' || event.key === 'Backspace') { event.preventDefault(); removeLayer(selected.id); return }
      if (event.key === 'Escape') { setSelectedId(null); return }
      const step = event.shiftKey ? 20 : 2
      const move: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
      if (move[event.key]) {
        event.preventDefault()
        patchLayer(selected.id, { x: selected.x + move[event.key][0], y: selected.y + move[event.key][1] }, 'nudge')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selected, undo, redo, duplicateLayer, removeLayer, patchLayer, paste])

  // Leaving with unsaved work asks first.
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  // ── Saving ─────────────────────────────────────────────────────────────────
  const toBlob = async (source: Doc, type = 'image/jpeg') => {
    await document.fonts?.ready
    const output = document.createElement('canvas')
    output.width = source.w
    output.height = source.h
    renderDoc(output.getContext('2d') as CanvasRenderingContext2D, source, get)
    const blob = await new Promise<Blob | null>(resolve => output.toBlob(resolve, type, 0.92))
    if (!blob) throw new Error('The image could not be made.')
    return blob
  }

  const download = async () => {
    if (!doc) return
    try {
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await toBlob(doc, 'image/png'))
      link.download = `${(name.trim() || 'image').replace(/[^\w-]+/g, '-')}.png`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 4000)
    } catch (error) {
      toast(error instanceof Error ? error.message : 'The image could not be made.', 'bad')
    }
  }

  // The same design in every size, each saved as its own image.
  const saveAllSizes = async () => {
    if (!doc) return
    setSaving(true)
    try {
      let made = 0
      for (const target of SIZES) {
        if (target.w === doc.w && target.h === doc.h) continue
        const sized = resizeDoc(doc, target.w, target.h)
        const form = new FormData()
        form.append('file', await toBlob(sized), 'creative.jpg')
        form.append('name', `${name.trim() || 'Image'} (${target.label})`.slice(0, 160))
        form.append('design', JSON.stringify(sized))
        form.append('kind', 'creative')
        form.append('product_ids', JSON.stringify(products.map(product => product.id)))
        await studioApi.saveAsset(form)
        made += 1
      }
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      toast(`${made} more sizes saved to Images. Open each one to adjust it.`, 'good')
    } catch (error) {
      toast(errorMessage(error, 'The other sizes could not be saved.'), 'bad')
    } finally {
      setSaving(false)
    }
  }

  const save = async (thenPost: boolean) => {
    if (!doc) return
    setSaving(true)
    try {
      const blob = await toBlob(doc)
      const form = new FormData()
      form.append('file', blob, 'creative.jpg')
      form.append('name', name.trim().slice(0, 160))
      form.append('design', JSON.stringify(doc))
      if (!savedId) {
        form.append('kind', 'creative')
        form.append('product_ids', JSON.stringify(products.map(product => product.id)))
      }
      const asset = await studioApi.saveAsset(form, savedId ?? undefined)
      setSavedId(asset.id)
      setDirty(false)
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      void queryClient.invalidateQueries({ queryKey: ['studio', 'asset', asset.id] })
      void queryClient.invalidateQueries({ queryKey: ['studio', 'posts'] })
      toast('Image saved', 'good')
      if (thenPost) {
        const query = new URLSearchParams({ assets: asset.id })
        if (products.length) query.set('products', products.map(product => product.id).join(','))
        navigate(`/studio/compose?${query.toString()}`)
      } else if (!assetId) {
        navigate(`/studio/editor?asset=${asset.id}`, { replace: true })
      }
    } catch (error) {
      toast(errorMessage(error, error instanceof Error ? error.message : 'The image could not be saved.'), 'bad')
    } finally {
      setSaving(false)
    }
  }

  const closeFilming = useCallback(() => setFilming(false), [])
  const saveVideo = async ({ video, doc: filmed }: SavedMotion, thenPost: boolean) => {
    setSaving(true)
    try {
      const form = new FormData()
      form.append('file', video.blob, 'video.mp4')
      form.append('poster', video.poster, 'poster.jpg')
      form.append('kind', 'video')
      form.append('name', name.trim().slice(0, 160))
      form.append('design', JSON.stringify(filmed))
      form.append('product_ids', JSON.stringify(products.map(product => product.id)))
      const asset = await studioApi.saveAsset(form)
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      toast('Video saved', 'good')
      setFilming(false)
      if (thenPost) {
        const query = new URLSearchParams({ assets: asset.id })
        if (products.length) query.set('products', products.map(product => product.id).join(','))
        navigate(`/studio/compose?${query.toString()}`)
      }
    } catch (error) {
      toast(errorMessage(error, 'The video could not be saved.'), 'bad')
    } finally {
      setSaving(false)
    }
  }

  const resize = (key: string) => {
    const next = SIZES.find(item => item.key === key)
    if (doc && next) change(resizeDoc(doc, next.w, next.h))
  }

  if (!status.can?.create) {
    return <div className="st-page"><p className="st-note">Making images needs the "Create posts and images" permission. Ask your company admin.</p></div>
  }
  if (!doc) return <div className="st-loading" aria-label="Loading the editor" />

  const box = selected ? layerSize(selected) : null
  const usedMedia = mediaIds(doc).join(',')
  const mediaNames = names
  const reach = box ? (Math.hypot(box.w, box.h) / 2) * scale : 0
  const sizeKey = SIZES.find(item => item.w === doc.w && item.h === doc.h)?.key ?? ''

  return (
    <div className="st-editor">
      <div className="st-editor-bar">
        <input className="st-input st-editor-name" value={name} onChange={event => { setName(event.target.value); setDirty(true) }} aria-label="Image name" placeholder="Image name" />
        <select className="st-select" value={sizeKey} onChange={event => resize(event.target.value)} aria-label="Image size">
          {!sizeKey && <option value="">{doc.w} × {doc.h}</option>}
          {SIZES.map(item => <option key={item.key} value={item.key}>{item.label} · {item.w} × {item.h}</option>)}
        </select>
        <span className="st-tool-pair">
          <button type="button" className="st-tool" onClick={undo} disabled={steps.undo === 0} title="Undo (Ctrl+Z)" aria-label="Undo"><Icon name="undo" /></button>
          <button type="button" className="st-tool" onClick={redo} disabled={steps.redo === 0} title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><Icon name="redo" /></button>
        </span>
        {dirty ? <span className="st-unsaved">Unsaved changes</span> : savedId ? <span className="st-saved">Saved</span> : null}
        {doc.h / doc.w > 1.6 && <Button small tone="quiet" aria-pressed={safe} onClick={() => setSafe(!safe)}>{safe ? 'Hide safe area' : 'Show safe area'}</Button>}
        <span className="st-editor-space" />
        <Button small tone="quiet" icon="download" onClick={download}>Download</Button>
        <Button small tone="quiet" icon="sizes" onClick={saveAllSizes} disabled={saving} title="Save this design in the other three sizes too">All sizes</Button>
        <Button small tone="quiet" icon="video" onClick={() => setFilming(true)} title="Turn this design into a short video without sound">Make video</Button>
        <i className="st-bar-rule" aria-hidden="true" />
        <Button small icon="save" onClick={() => save(false)} busy={saving}>Save image</Button>
        <Button small tone="primary" icon="send" onClick={() => save(true)} busy={saving}>Save and write the post</Button>
      </div>
      <div className="st-editor-body">
        <AddPanel products={products} uploads={uploads} facts={facts} uploading={uploading} used={usedMedia} arriving={arriving.join(',')}
          onImage={addImage} onRemoveImage={removeMedia} onText={addText} onShape={addShape} onUpload={upload} onLook={applyLook} />
        <div className="st-editor-stage" ref={stage}>
          <div className="st-canvas-wrap" style={{ width: doc.w * scale, height: doc.h * scale }}>
            <canvas ref={canvas} style={{ width: doc.w * scale, height: doc.h * scale }} />
            <div className="st-canvas-overlay" ref={overlay} tabIndex={-1} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
              onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
              onDoubleClick={() => { if (selected?.type === 'text') textFocus.current?.focus() }}>
              {safe && doc.h / doc.w > 1.6 && <><i className="st-safe is-top">Kept clear for the app's top bar</i><i className="st-safe is-bottom">Kept clear for the reply bar</i></>}
              {guides.x && <i className="st-guide is-x" />}
              {guides.y && <i className="st-guide is-y" />}
              {selected && box && (
                <div className="st-select-box" style={{
                  left: (selected.x - box.w / 2) * scale, top: (selected.y - box.h / 2) * scale,
                  width: box.w * scale, height: box.h * scale, transform: `rotate(${selected.rot}deg)`,
                }}>
                  <span className="st-handle is-turn" data-handle="turn" title="Turn" />
                  <span className="st-handle is-size" data-handle="size" title="Resize" />
                </div>
              )}
              {selected && box && !live && (
                <div className="st-quick" role="toolbar" aria-label="Selected layer" onPointerDown={event => event.stopPropagation()} onDoubleClick={event => event.stopPropagation()}
                  style={{ left: Math.min(Math.max(selected.x * scale, 150), doc.w * scale - 150), top: selected.y * scale - reach - 62 < 6 ? Math.min(selected.y * scale + reach + 14, doc.h * scale - 44) : selected.y * scale - reach - 62 }}>
                  {selected.type === 'image' && (
                    <button type="button" onClick={() => patchLayer(selected.id, { knockout: !selected.knockout })}><Icon name="cut" size={15} />{selected.knockout ? 'Background back' : 'Remove background'}</button>
                  )}
                  <button type="button" onClick={() => duplicateLayer(selected.id)} title="Duplicate" aria-label="Duplicate"><Icon name="copy" size={15} /></button>
                  <button type="button" onClick={() => orderLayer(selected.id, 1)} title="Bring forward" aria-label="Bring forward"><Icon name="forward" size={15} /></button>
                  <button type="button" onClick={() => orderLayer(selected.id, -1)} title="Send back" aria-label="Send back"><Icon name="backward" size={15} /></button>
                  <button type="button" className="is-danger" onClick={() => removeLayer(selected.id)} title="Remove (Delete)" aria-label="Remove"><Icon name="trash" size={15} /></button>
                </div>
              )}
            </div>
          </div>
          <p className="st-editor-tip">Drag to move. Pull the corner to resize, the top dot to turn. Click a selected layer again to reach the one under it.</p>
        </div>
        <SettingsPanel doc={doc} selected={selected} accent={accent} names={mediaNames} patchLayer={patchLayer} textFocus={textFocus}
          setBackground={(bg: Background, key?: string) => change(current => ({ ...current, bg }), key ? `bg:${key}` : '')}
          onSelect={setSelectedId} onOrder={orderLayer} onDuplicate={duplicateLayer} onDelete={removeLayer} onAlign={alignLayer} />
      </div>
      {filming && <VideoMaker doc={doc} images={get} name={name} saving={saving} onSave={(made, thenPost) => void saveVideo(made, thenPost)} onClose={closeFilming} />}
    </div>
  )
}
