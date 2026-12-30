// A design and a motion become a short MP4, made in the browser: each frame is drawn on a canvas,
// encoded as H.264 by the browser's own encoder (WebCodecs) and written into an MP4 file here.
// No sound track. The file is a plain MP4 with its index at the front, which is what the social
// networks ask for.
import { renderDoc } from './engine'
import type { Doc, ImageSource } from './engine'
import { drawMotion } from './motion'
import type { MotionKey } from './motion'

export const FPS = 30
const LONG_SIDE = 1920
// Baseline first: every player and network reads it, and it never reorders frames.
const CODECS = ['avc1.42E028', 'avc1.4D0028', 'avc1.640028']

const even = (value: number) => Math.max(2, Math.floor(value / 2) * 2)

/** Pixel size of the video for a design: the design's own size, even numbers, long side up to 1920. */
export const videoSize = (doc: Doc) => {
  const scale = Math.min(1, LONG_SIDE / Math.max(doc.w, doc.h))
  return { w: even(doc.w * scale), h: even(doc.h * scale) }
}

const encoderConfig = async (w: number, h: number): Promise<VideoEncoderConfig | null> => {
  if (typeof VideoEncoder === 'undefined' || typeof VideoFrame === 'undefined') return null
  for (const codec of CODECS) {
    const config: VideoEncoderConfig = {
      codec, width: w, height: h, framerate: FPS, bitrate: Math.round(w * h * FPS * 0.1), bitrateMode: 'variable', avc: { format: 'avc' },
    }
    try {
      if ((await VideoEncoder.isConfigSupported(config)).supported) return config
    } catch { /* try the next profile */ }
  }
  return null
}

/** Whether this browser can make the video at all. */
export const canMakeVideo = async (doc: Doc) => {
  const { w, h } = videoSize(doc)
  return (await encoderConfig(w, h)) !== null
}

// ── MP4 ──────────────────────────────────────────────────────────────────────

type Part = number[] | Uint8Array
const u16 = (value: number) => [(value >>> 8) & 255, value & 255]
const u32 = (value: number) => [(value >>> 24) & 255, (value >>> 16) & 255, (value >>> 8) & 255, value & 255]
const chars = (value: string) => [...value].map(char => char.charCodeAt(0))
const zeros = (count: number) => new Array<number>(count).fill(0)

const box = (type: string, ...parts: Part[]): Uint8Array => {
  const size = 8 + parts.reduce((sum, part) => sum + part.length, 0)
  const out = new Uint8Array(size)
  out.set(u32(size), 0)
  out.set(chars(type), 4)
  let at = 8
  for (const part of parts) { out.set(part, at); at += part.length }
  return out
}
const fullBox = (type: string, version: number, flags: number, ...parts: Part[]) => box(type, [version, ...u32(flags).slice(1)], ...parts)

const MATRIX = [0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000].flatMap(u32)
const PRIMARIES: Record<string, number> = { bt709: 1, bt470bg: 5, smpte170m: 6 }
const TRANSFER: Record<string, number> = { bt709: 1, smpte170m: 6, 'iec61966-2-1': 13 }
const COEFFICIENTS: Record<string, number> = { rgb: 0, bt709: 1, bt470bg: 5, smpte170m: 6 }

interface Sample { data: Uint8Array; key: boolean }
interface Track { w: number; h: number; avcC: Uint8Array; color: VideoColorSpaceInit | null }

/** One H.264 track, every sample the same length in time, index (moov) before the pictures (mdat). */
const mp4 = (samples: Sample[], track: Track): Blob => {
  const timescale = FPS * 1000, step = 1000
  const millis = Math.round((samples.length * 1000) / FPS)
  const { w, h, color } = track
  const colr = color && color.primaries && color.transfer && color.matrix && PRIMARIES[color.primaries] && TRANSFER[color.transfer] && color.matrix in COEFFICIENTS
    ? box('colr', chars('nclx'), u16(PRIMARIES[color.primaries]), u16(TRANSFER[color.transfer]), u16(COEFFICIENTS[color.matrix]), [color.fullRange ? 0x80 : 0])
    : new Uint8Array(0)
  const entry = box('avc1', zeros(6), u16(1), zeros(16), u16(w), u16(h), u32(0x00480000), u32(0x00480000), zeros(4), u16(1), zeros(32), u16(0x18), u16(0xffff),
    box('avcC', track.avcC), colr)
  const keys = samples.flatMap((sample, index) => (sample.key ? [index + 1] : []))
  const moov = (firstByte: number) => box('moov',
    fullBox('mvhd', 0, 0, zeros(8), u32(1000), u32(millis), u32(0x10000), u16(0x100), zeros(10), MATRIX, zeros(24), u32(2)),
    box('trak',
      fullBox('tkhd', 0, 3, zeros(8), u32(1), zeros(4), u32(millis), zeros(8), zeros(8), MATRIX, u32(w << 16), u32(h << 16)),
      box('mdia',
        fullBox('mdhd', 0, 0, zeros(8), u32(timescale), u32(samples.length * step), u16(0x55c4), zeros(2)),
        fullBox('hdlr', 0, 0, zeros(4), chars('vide'), zeros(12), chars('VideoHandler'), [0]),
        box('minf',
          fullBox('vmhd', 0, 1, zeros(8)),
          box('dinf', fullBox('dref', 0, 0, u32(1), fullBox('url ', 0, 1))),
          box('stbl',
            fullBox('stsd', 0, 0, u32(1), entry),
            fullBox('stts', 0, 0, u32(1), u32(samples.length), u32(step)),
            fullBox('stss', 0, 0, u32(keys.length), keys.flatMap(u32)),
            fullBox('stsc', 0, 0, u32(1), u32(1), u32(samples.length), u32(1)),
            fullBox('stsz', 0, 0, u32(0), u32(samples.length), samples.flatMap(sample => u32(sample.data.length))),
            fullBox('stco', 0, 0, u32(1), u32(firstByte)))))))
  const ftyp = box('ftyp', chars('isom'), u32(0x200), chars('isomiso2avc1mp41'))
  const index = moov(ftyp.length + moov(0).length + 8)
  const payload = samples.reduce((sum, sample) => sum + sample.data.length, 0)
  return new Blob([ftyp, index, new Uint8Array([...u32(8 + payload), ...chars('mdat')]), ...samples.map(sample => sample.data)] as BlobPart[], { type: 'video/mp4' })
}

// ── Making ───────────────────────────────────────────────────────────────────

export interface MadeVideo { blob: Blob; poster: Blob; w: number; h: number; seconds: number }

// A turn of the event loop that is not slowed down while the tab is in the background.
const breathe = () => new Promise<void>(resolve => {
  const channel = new MessageChannel()
  channel.port1.onmessage = () => resolve()
  channel.port2.postMessage(0)
})

export const makeVideo = async ({ doc, images, motion, seconds, onProgress, stopped }: {
  doc: Doc; images: ImageSource; motion: MotionKey; seconds: number
  onProgress?: (share: number) => void; stopped?: () => boolean
}): Promise<MadeVideo> => {
  await document.fonts?.ready
  const { w, h } = videoSize(doc)
  const config = await encoderConfig(w, h)
  if (!config) throw new Error('This browser cannot make videos. Use a current Chrome, Edge or Safari.')
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d') as CanvasRenderingContext2D
  const samples: Sample[] = []
  // Filled in by the encoder as it answers.
  const got: { avcC: Uint8Array | null; color: VideoColorSpaceInit | null; failure: Error | null; stamp: number } = { avcC: null, color: null, failure: null, stamp: -1 }
  const encoder = new VideoEncoder({
    output: (chunk, meta) => {
      const data = new Uint8Array(chunk.byteLength)
      chunk.copyTo(data)
      if (chunk.timestamp <= got.stamp) got.failure = got.failure ?? new Error('The video frames came out of order.')
      got.stamp = chunk.timestamp
      samples.push({ data, key: chunk.type === 'key' })
      const described = meta?.decoderConfig?.description
      if (described && !got.avcC) got.avcC = ArrayBuffer.isView(described) ? new Uint8Array(described.buffer, described.byteOffset, described.byteLength).slice() : new Uint8Array(described).slice()
      if (meta?.decoderConfig?.colorSpace && !got.color) got.color = meta.decoderConfig.colorSpace
    },
    error: error => { got.failure = got.failure ?? error },
  })
  encoder.configure(config)
  const total = Math.round(seconds * FPS)
  try {
    for (let index = 0; index < total; index++) {
      if (got.failure) throw got.failure
      if (stopped?.()) throw new DOMException('Stopped', 'AbortError')
      ctx.setTransform(w / doc.w, 0, 0, h / doc.h, 0, 0)
      drawMotion(ctx, doc, images, motion, index / FPS, seconds)
      const frame = new VideoFrame(canvas, { timestamp: Math.round((index * 1e6) / FPS), duration: Math.round(1e6 / FPS) })
      // A full picture every two seconds, so a player can start anywhere near.
      encoder.encode(frame, { keyFrame: index % (FPS * 2) === 0 })
      frame.close()
      while (encoder.encodeQueueSize > 2) await breathe()
      if (index % 3 === 0) { onProgress?.(index / total); await breathe() }
    }
    await encoder.flush()
  } finally {
    if (encoder.state !== 'closed') encoder.close()
  }
  if (got.failure) throw got.failure
  if (!got.avcC || samples.length !== total) throw new Error('The video could not be made in this browser.')
  onProgress?.(1)
  // The still shown before the video plays: the finished design.
  ctx.setTransform(w / doc.w, 0, 0, h / doc.h, 0, 0)
  renderDoc(ctx, doc, images)
  const poster = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.9))
  if (!poster) throw new Error('The video could not be made in this browser.')
  return { blob: mp4(samples, { w, h, avcC: got.avcC, color: got.color }), poster, w, h, seconds: total / FPS }
}
