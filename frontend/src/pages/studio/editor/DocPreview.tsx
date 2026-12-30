import { useEffect, useRef } from 'react'
import type { Doc } from './engine'
import { mediaIds, renderDoc } from './engine'
import { useImages } from './useImages'

/** A small, non-interactive rendering of a document. */
export default function DocPreview({ doc, width, className }: { doc: Doc; width: number; className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { get, tick } = useImages(mediaIds(doc))
  const scale = width / doc.w

  useEffect(() => {
    const node = canvas.current
    const ctx = node?.getContext('2d')
    if (!node || !ctx) return
    const ratio = Math.min(2, window.devicePixelRatio || 1)
    node.width = Math.round(doc.w * scale * ratio)
    node.height = Math.round(doc.h * scale * ratio)
    ctx.setTransform(scale * ratio, 0, 0, scale * ratio, 0, 0)
    renderDoc(ctx, doc, get)
    // Fonts can arrive after the first paint; draw once more when they have.
    let alive = true
    void document.fonts?.ready.then(() => { if (alive) { ctx.setTransform(scale * ratio, 0, 0, scale * ratio, 0, 0); renderDoc(ctx, doc, get) } })
    return () => { alive = false }
  }, [doc, scale, get, tick])

  return <canvas ref={canvas} className={className} style={{ width, height: doc.h * scale }} />
}
