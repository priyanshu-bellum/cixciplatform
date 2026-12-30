// Starting layouts for a product image. Every word on them is a product fact (name, device,
// MSRP) or the seller's own name; nothing is invented.
import type { Background, Doc, Layer } from './engine'
import { imageLayer, shapeLayer, textLayer } from './engine'

export const STUDIO_ACCENT = '#ff4f8b'

export interface LookInput {
  w: number; h: number
  name: string
  brand: string            // seller name from the brand profile
  device: string           // first device the product was added for, or ''
  msrp: string | null
  accent: string           // brand color or the studio default
  image: { media: string; w: number; h: number } | null
  logo: { media: string; w: number; h: number } | null
}

export interface Look { key: string; label: string; hint: string; swatch: [string, string]; build: (input: LookInput) => Doc }

const fit = (image: { w: number; h: number }, maxW: number, maxH: number) => {
  const scale = Math.min(maxW / (image.w || 1), maxH / (image.h || 1))
  return { w: (image.w || 1) * scale, h: (image.h || 1) * scale }
}

const shade = (hex: string, amount: number) => {
  const value = parseInt(hex.slice(1), 16)
  const mix = (channel: number) => Math.round(amount < 0 ? channel * (1 + amount) : channel + (255 - channel) * amount)
  const r = mix((value >> 16) & 255), g = mix((value >> 8) & 255), b = mix(value & 255)
  return `#${((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1)}`
}

const readable = (hex: string) => {
  const value = parseInt(hex.slice(1), 16)
  const luminance = (0.299 * ((value >> 16) & 255) + 0.587 * ((value >> 8) & 255) + 0.114 * (value & 255)) / 255
  return luminance > 0.6 ? '#15101c' : '#ffffff'
}

const doc = (input: LookInput, bg: Background, layers: (Layer | null)[]): Doc =>
  ({ v: 1, w: input.w, h: input.h, bg, layers: layers.filter((layer): layer is Layer => layer !== null) })

const product = (input: LookInput, maxW: number, maxH: number, x: number, y: number, patch = {}) =>
  input.image ? imageLayer(input.image.media, fit(input.image, maxW, maxH).w, fit(input.image, maxW, maxH).h, { x, y, ...patch }) : null

const logo = (input: LookInput, x: number, y: number, size: number) =>
  input.logo ? imageLayer(input.logo.media, fit(input.logo, size * 2.4, size).w, fit(input.logo, size * 2.4, size).h, { x, y, shadow: 0 }) : null

export const LOOKS: Look[] = [
  {
    key: 'spotlight', label: 'Spotlight', hint: 'Product under a single light', swatch: ['#3b2f52', '#120e1a'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h)
      return doc(input, { type: 'spot', a: shade(input.accent, -0.35), b: '#0f0b16' }, [
        product(input, w * 0.7, h * 0.58, w / 2, h * 0.44, { shadow: 0.7 }),
        textLayer(input.name, { x: w / 2, y: h * 0.84, align: 'center', size: Math.round(unit * 0.058), width: w * 0.84, weight: 700 }),
        input.brand ? textLayer(input.brand, { x: w / 2, y: h * 0.93, align: 'center', font: 'sans', size: Math.round(unit * 0.028), weight: 500, color: '#cfc4dc', width: w * 0.8 }) : null,
        logo(input, w / 2, h * 0.08, unit * 0.07),
      ])
    },
  },
  {
    key: 'poster', label: 'Poster', hint: 'Big name, product breaking the frame', swatch: ['#ff4f8b', '#ffc857'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h)
      const ink = readable(input.accent)
      return doc(input, { type: 'solid', a: input.accent }, [
        textLayer(input.name, { x: w * 0.5, y: h * 0.22, size: Math.round(unit * 0.115), width: w * 0.86, weight: 800, color: ink, lineHeight: 0.96, spacing: -2 }),
        product(input, w * 0.78, h * 0.6, w * 0.56, h * 0.66, { rot: -8, shadow: 0.6 }),
        input.msrp ? textLayer(`MSRP $${input.msrp}`, { x: w * 0.2, y: h * 0.92, font: 'sans', size: Math.round(unit * 0.034), weight: 600, color: readable(ink), plate: ink, width: w * 0.5, platePad: Math.round(unit * 0.02), plateRadius: 999 }) : null,
        logo(input, w * 0.84, h * 0.93, unit * 0.06),
      ])
    },
  },
  {
    key: 'split', label: 'Split', hint: 'Words on one side, product on the other', swatch: ['#f4ede4', '#1d1628'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h), wide = w >= h
      const block = wide ? shapeLayer({ x: w * 0.25, y: h / 2, w: w * 0.5, h, fill: '#f4ede4' }) : shapeLayer({ x: w / 2, y: h * 0.8, w, h: h * 0.4, fill: '#f4ede4' })
      const tx = wide ? w * 0.25 : w / 2, ty = wide ? h * 0.44 : h * 0.76, tw = wide ? w * 0.4 : w * 0.84
      return doc(input, { type: 'linear', a: shade(input.accent, -0.2), b: shade(input.accent, -0.6), angle: 120 }, [
        block,
        product(input, wide ? w * 0.42 : w * 0.74, wide ? h * 0.78 : h * 0.5, wide ? w * 0.75 : w / 2, wide ? h / 2 : h * 0.31, { shadow: 0.5 }),
        textLayer(input.name, { x: tx, y: ty, size: Math.round(unit * 0.07), width: tw, weight: 700, color: '#15101c', lineHeight: 1 }),
        input.device ? textLayer(`Fits ${input.device}`, { x: tx, y: ty + unit * 0.14, font: 'sans', size: Math.round(unit * 0.032), weight: 500, color: '#4b4059', width: tw }) : null,
        input.msrp ? textLayer(`$${input.msrp}`, { x: tx, y: ty + unit * 0.23, font: 'sans', size: Math.round(unit * 0.04), weight: 700, color: '#f4ede4', plate: '#15101c', width: tw, platePad: Math.round(unit * 0.018), plateRadius: 12 }) : null,
        logo(input, tx, wide ? h * 0.1 : h * 0.95, unit * 0.055),
      ])
    },
  },
  {
    key: 'fits', label: 'Fits your device', hint: 'Leads with the device it was added for', swatch: ['#7ce0c3', '#17111f'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h)
      return doc(input, { type: 'linear', a: '#1b1526', b: '#0f0b16', angle: 90 }, [
        shapeLayer({ shape: 'circle', x: w / 2, y: h * 0.54, w: unit * 0.82, h: unit * 0.82, fill: shade(input.accent, -0.15), opacity: 0.9 }),
        product(input, w * 0.62, h * 0.52, w / 2, h * 0.54, { shadow: 0.55 }),
        textLayer(input.device ? 'Made for' : 'Now available', { x: w / 2, y: h * 0.1, align: 'center', font: 'sans', size: Math.round(unit * 0.034), weight: 500, color: '#cfc4dc', width: w * 0.8 }),
        textLayer(input.device || input.name, { x: w / 2, y: h * 0.17, align: 'center', size: Math.round(unit * 0.075), weight: 800, width: w * 0.88, lineHeight: 1 }),
        input.device ? textLayer(input.name, { x: w / 2, y: h * 0.92, align: 'center', font: 'sans', size: Math.round(unit * 0.032), weight: 600, color: '#15101c', plate: '#f4ede4', width: w * 0.8, platePad: Math.round(unit * 0.02), plateRadius: 999 }) : null,
      ])
    },
  },
  {
    key: 'clean', label: 'Clean', hint: 'Light backdrop, product and name', swatch: ['#f6f2ec', '#d9d0c4'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h)
      return doc(input, { type: 'spot', a: '#ffffff', b: '#e6ded3' }, [
        product(input, w * 0.66, h * 0.6, w / 2, h * 0.44, { shadow: 0.3 }),
        textLayer(input.name, { x: w / 2, y: h * 0.84, align: 'center', font: 'serif', size: Math.round(unit * 0.05), weight: 600, color: '#15101c', width: w * 0.8 }),
        input.msrp ? textLayer(`MSRP $${input.msrp}`, { x: w / 2, y: h * 0.92, align: 'center', font: 'sans', size: Math.round(unit * 0.028), weight: 500, color: '#5a4f66', width: w * 0.8 }) : null,
        logo(input, w / 2, h * 0.07, unit * 0.06),
      ])
    },
  },
  {
    key: 'tilt', label: 'Tilt', hint: 'Two-tone backdrop with a tilted product', swatch: ['#ffc857', '#ff4f8b'],
    build: input => {
      const { w, h } = input, unit = Math.min(w, h)
      return doc(input, { type: 'linear', a: shade(input.accent, 0.25), b: input.accent, angle: 35 }, [
        shapeLayer({ x: w * 0.5, y: h * 0.98, w: w * 1.6, h: h * 0.5, rot: -9, fill: '#15101c' }),
        product(input, w * 0.7, h * 0.58, w * 0.5, h * 0.47, { rot: 6, shadow: 0.65 }),
        textLayer(input.name, { x: w * 0.5, y: h * 0.88, size: Math.round(unit * 0.06), weight: 700, width: w * 0.86, lineHeight: 1 }),
        logo(input, w * 0.14, h * 0.08, unit * 0.06),
      ])
    },
  },
]

export const lookByKey = (key: string | null) => LOOKS.find(look => look.key === key) ?? LOOKS[0]
