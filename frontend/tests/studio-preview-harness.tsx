// Marketing Studio with sample data and no backend, for looking at the screens while developing:
// run `npm run dev` and open /tests/studio-preview.html. Every API call is answered here from
// memory; nothing is sent anywhere. Not part of the built app.
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import api from '../src/lib/apiClient'
import { useAuthStore } from '../src/stores/authStore'
import StudioApp from '../src/pages/studio/StudioApp'

const svg = (body: string, w = 900, h = 1100) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${body}</svg>`
const caseArt = (color: string, lens: string) => svg(
  `<rect x="190" y="70" width="520" height="960" rx="92" fill="${color}"/>
   <rect x="190" y="70" width="520" height="960" rx="92" fill="none" stroke="rgba(0,0,0,.18)" stroke-width="10"/>
   <rect x="240" y="120" width="230" height="250" rx="60" fill="${lens}"/>
   <circle cx="310" cy="195" r="46" fill="#111"/><circle cx="400" cy="195" r="46" fill="#111"/><circle cx="355" cy="295" r="46" fill="#111"/>
   <circle cx="310" cy="195" r="18" fill="#3b4a6b"/><circle cx="400" cy="195" r="18" fill="#3b4a6b"/><circle cx="355" cy="295" r="18" fill="#3b4a6b"/>`)
const budsArt = (color: string) => svg(
  `<rect x="170" y="330" width="560" height="470" rx="150" fill="${color}"/>
   <rect x="170" y="520" width="560" height="10" fill="rgba(0,0,0,.14)"/>
   <circle cx="450" cy="640" r="14" fill="#7ce0c3"/>`, 900, 1100)
const chargerArt = (color: string) => svg(
  `<rect width="900" height="1100" fill="#f4f4f1"/><circle cx="450" cy="520" r="330" fill="${color}"/><circle cx="450" cy="520" r="250" fill="none" stroke="rgba(255,255,255,.35)" stroke-width="14"/>
   <rect x="425" y="840" width="50" height="220" rx="22" fill="#2b2b33"/>`)

const ART: Record<string, string> = {
  m1: caseArt('#2e4a8f', '#243a70'), m2: caseArt('#d9a5b3', '#c48d9c'), m3: budsArt('#f3f1ec'), m4: chargerArt('#1f1f26'), m5: caseArt('#3f6b55', '#33584a'),
}
const urls = new Map<string, string>()
const artUrl = (id: string) => {
  if (!urls.has(id)) urls.set(id, URL.createObjectURL(new Blob([ART[id] ?? ART.m1], { type: 'image/svg+xml' })))
  return urls.get(id) as string
}
// getImageUrl keeps absolute http(s) URLs as they are; blob: URLs are rewritten below.
const publicUrl = (id: string) => `http://studio-preview.invalid/${id}`
const nativeSrc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src') as PropertyDescriptor
Object.defineProperty(HTMLImageElement.prototype, 'src', {
  ...nativeSrc,
  set(value: string) {
    const match = /^http:\/\/studio-preview\.invalid\/([\w-]+)/.exec(value)
    nativeSrc.set?.call(this, match ? (uploads.get(match[1]) ?? artUrl(match[1])) : value)
  },
})
const uploads = new Map<string, string>()

const products = [
  { id: 'p1', name: 'ZIZO Bolt Case', sku: 'ZZ-BOLT-IPH18P-BL', brand: 'ZIZO', category: 'Cases', color: 'Blue', short_description: 'Slim two-layer case with a raised camera edge.', msrp: '29.99', devices: ['iPhone 18 Pro', 'iPhone 18 Pro Max'], images: [{ asset_id: 'm1', url: publicUrl('m1'), width: 900, height: 1100 }, { asset_id: 'm5', url: publicUrl('m5'), width: 900, height: 1100 }] },
  { id: 'p2', name: 'Nimbus9 Aurora Case', sku: 'N9-AUR-S26-PK', brand: 'Nimbus9', category: 'Cases', color: 'Pink', short_description: 'Soft-touch case with a pearl finish.', msrp: '34.99', devices: ['Galaxy S26'], images: [{ asset_id: 'm2', url: publicUrl('m2'), width: 900, height: 1100 }] },
  { id: 'p3', name: 'CLICK True Wireless Earbuds', sku: 'CH-TWS-INEARC-WH', brand: 'CLICK', category: 'Headphones', color: 'White', short_description: 'Bluetooth earbuds with a pocket charging case.', msrp: '24.99', devices: ['Pixel 9 Pro XL', 'iPhone 18 Pro'], images: [{ asset_id: 'm3', url: publicUrl('m3'), width: 900, height: 1100 }] },
  { id: 'p4', name: 'ZIZO PowerVault Wireless Charger', sku: 'ZZ-PV-WC15', brand: 'ZIZO', category: 'Wireless Chargers', color: 'Black', short_description: '15W wireless charging pad.', msrp: null, devices: [], images: [{ asset_id: 'm4', url: publicUrl('m4'), width: 900, height: 1100 }] },
  { id: 'p5', name: 'Legacy Cable Clip', sku: 'LG-CLIP-01', brand: 'Generic', category: 'Cables', color: '', short_description: '', msrp: '4.99', devices: [], images: [] },
]

type Row = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
const assets: Row[] = []
const posts: Row[] = []
// Open the preview with ?ai=1 to see the studio as it is with AI assistance switched on.
const aiOn = new URLSearchParams(location.search).has('ai')
let brand: Row = {
  brand_name: 'Kaseory Wireless', tone: 'friendly', voice_notes: '', avoid_words: [], hashtags: ['Kaseory'], storefront_url_template: 'https://kaseory.example/products/{sku}',
  brand_color: '', logo_asset: null, timezone: 'America/New_York', ai_assist: aiOn, version: 1, updated_at: new Date().toISOString(),
}
const connections = { configured: false, provider: 'ayrshare', networks: ['facebook', 'instagram', 'linkedin'].map(network => ({ network, state: 'disconnected', display_name: '', profile_url: '', verified_at: null })) }
let next = 1
const id = (prefix: string) => `${prefix}${next++}`
const now = () => new Date().toISOString()
const postRow = (post: Row) => ({ ...post, assets: post.asset_ids.map((value: string) => assets.find(asset => asset.id === value)).filter(Boolean), approved: !!post.approved_digest, problems: [] })

const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
  const path = (config.url ?? '').replace(/\?.*$/, '')
  const method = (config.method ?? 'get').toLowerCase()
  const form = config.data instanceof FormData ? config.data : null
  const body: Row = form ? {} : typeof config.data === 'string' ? JSON.parse(config.data || '{}') : (config.data ?? {})
  const answer = (data: unknown, status = 200): AxiosResponse => {
    if (status >= 400) throw Object.assign(new Error('Request failed'), { response: { status, data }, config })
    return { data, status, statusText: 'OK', headers: {}, config }
  }
  await new Promise(resolve => setTimeout(resolve, 180))
  const media = /^\/marketing\/media\/([\w-]+)\/$/.exec(path)
  if (media) return answer(await fetch(uploads.get(media[1]) ?? artUrl(media[1])).then(response => response.blob()))
  if (path === '/tenant/users/me/') return answer(useAuthStore.getState().user)
  if (path === '/marketing/status/') return answer({
    role: 'buyer', available: true, reason: '', can: { view: true, create: true, approve: true, publish: true, connect: true, brand: true },
    ai_available: aiOn, publishing_configured: false, networks: ['facebook', 'instagram', 'linkedin'], company_name: 'Kaseory Wireless', entity_name: 'HQ',
  })
  if (path === '/marketing/products/') {
    const params = (config.params ?? {}) as Row
    const term = String(params.search ?? '').toLowerCase()
    const ids = params.ids ? String(params.ids).split(',') : null
    const rows = products.filter(row => (!ids || ids.includes(row.id)) && (!term || `${row.name} ${row.sku} ${row.brand}`.toLowerCase().includes(term)))
    return answer({ count: rows.length, page: 1, page_size: 24, results: rows })
  }
  if (path === '/marketing/brand/') {
    if (method === 'put') brand = { ...brand, ...body, version: brand.version + 1 }
    return answer(brand)
  }
  if (path === '/marketing/connections/' || path === '/marketing/connections/refresh/') return answer(connections)
  if (path === '/marketing/connections/link/') return answer({ detail: 'Publishing is not set up yet. CIXCI still has to connect its publishing service.' }, 400)
  if (path === '/marketing/captions/') {
    if (body.rewrite) {
      const said = String(body.current_caption ?? '')
      const changed = body.rewrite === 'shorter' ? said.split('. ')[0].replace(/\.?$/, '.') : body.rewrite === 'emoji' ? `${said} ✨📱` : `${said} (${body.rewrite})`
      return answer({ id: id('g'), source: 'ai', notice: '', ai_on: true, variants: [{ caption: changed, hashtags: [], warnings: [] }] })
    }
    const chosen = products.filter(row => (body.product_ids ?? []).includes(row.id))
    const first = chosen[0] ?? products[0]
    const price = body.show_price && first.msrp ? ` MSRP $${first.msrp}.` : ''
    const said = body.note ? ` ${String(body.note).replace(/\.?$/, '.')}` : ''
    return answer({ id: id('g'), source: aiOn ? 'ai' : 'template', notice: '', ai_on: aiOn, variants: [
      { caption: `${first.name} at ${brand.brand_name}.${price} ${first.short_description}${said}`.trim(), hashtags: ['Kaseory', first.brand], warnings: [] },
      { caption: `Meet ${first.name}.${first.devices.length ? ` Fits ${first.devices.slice(0, 3).join(', ')}.` : ''}${price}`, hashtags: ['Kaseory', first.brand], warnings: [] },
      { caption: `${first.name}: ready when you are at ${brand.brand_name}.${price}`, hashtags: ['Kaseory', first.brand], warnings: [] },
    ] })
  }
  if (path === '/marketing/assets/') {
    if (method === 'get') {
      const kind = (config.params as Row | undefined)?.kind
      return answer({ results: assets.filter(asset => !kind || asset.kind === kind) })
    }
    const file = form?.get('file') as Blob
    const mediaId = id('u')
    uploads.set(mediaId, URL.createObjectURL(file))
    // A video comes with its still picture; the list shows the still.
    const poster = form?.get('poster') as Blob | null
    const stillId = poster ? id('u') : mediaId
    if (poster) uploads.set(stillId, URL.createObjectURL(poster))
    const size = await createImageBitmap(poster ?? file).catch(() => ({ width: 1080, height: 1080 }))
    const length = poster ? await new Promise<number>(resolve => {
      const probe = document.createElement('video')
      probe.onloadedmetadata = () => resolve(Math.round(probe.duration * 1000))
      probe.onerror = () => resolve(0)
      probe.src = uploads.get(mediaId) as string
    }) : 0
    const asset = {
      id: id('a'), kind: String(form?.get('kind') ?? 'creative'), name: String(form?.get('name') ?? ''), media_asset: mediaId, url: publicUrl(stillId),
      is_video: !!poster, duration_ms: length,
      width: size.width, height: size.height, product_ids: JSON.parse(String(form?.get('product_ids') ?? '[]')), has_design: !!form?.get('design'),
      design: form?.get('design') ? JSON.parse(String(form.get('design'))) : null, updated_at: now(), updated_by: 'You',
    }
    assets.unshift(asset)
    return answer(asset, 201)
  }
  const assetPath = /^\/marketing\/assets\/([\w-]+)\/(replace\/)?$/.exec(path)
  if (assetPath) {
    const asset = assets.find(row => row.id === assetPath[1])
    if (!asset) return answer({ detail: 'Image not found.' }, 404)
    if (method === 'delete') { assets.splice(assets.indexOf(asset), 1); return answer(null, 204) }
    if (assetPath[2] && form) {
      const file = form.get('file') as Blob
      const mediaId = id('u')
      uploads.set(mediaId, URL.createObjectURL(file))
      const size = await createImageBitmap(file).catch(() => ({ width: asset.width, height: asset.height }))
      Object.assign(asset, { media_asset: mediaId, url: publicUrl(mediaId), width: size.width, height: size.height, name: String(form.get('name') ?? asset.name), design: JSON.parse(String(form.get('design') ?? 'null')), updated_at: now() })
    }
    return answer(asset)
  }
  if (path === '/marketing/posts/') {
    if (method === 'get') return answer({ results: posts.map(postRow) })
    const post = {
      id: id('post'), status: 'draft', goal: 'product_awareness', product_ids: [], caption: '', link: '', show_price: false, asset_ids: [], networks: [],
      ai_generated: false, version: 1, approved_digest: '', approved_by: '', approved_at: null, scheduled_at: null, timezone: brand.timezone, hold_reason: '',
      published_at: null, created_by: 'You', created_at: now(), updated_at: now(), results: [], ...body,
    }
    posts.unshift(post)
    return answer(postRow(post), 201)
  }
  const postPath = /^\/marketing\/posts\/([\w-]+)\/(\w+\/)?$/.exec(path)
  if (postPath) {
    const post = posts.find(row => row.id === postPath[1])
    if (!post) return answer({ detail: 'Post not found.' }, 404)
    const action = postPath[2]?.replace('/', '')
    if (method === 'delete') { posts.splice(posts.indexOf(post), 1); return answer(null, 204) }
    if (method === 'patch') Object.assign(post, body, { status: 'draft', approved_digest: '', version: post.version + 1, scheduled_at: null, updated_at: now() })
    if (action === 'approve') Object.assign(post, { status: 'approved', approved_digest: 'x', approved_by: 'You', approved_at: now() })
    if (action === 'schedule') return answer({ detail: 'Publishing is not set up yet.' }, 400)
    if (action === 'cancel') post.status = 'cancelled'
    if (action === 'duplicate') {
      const copy = { ...post, id: id('post'), status: 'draft', approved_digest: '', results: [], created_at: now(), updated_at: now() }
      posts.unshift(copy)
      return answer(postRow(copy), 201)
    }
    return answer(postRow(post))
  }
  return answer({ detail: `No sample answer for ${method.toUpperCase()} ${path}` }, 404)
}

api.defaults.adapter = adapter
localStorage.setItem('access', 'preview')
useAuthStore.setState({
  user: { id: 'u1', email: 'buyer@kaseory.example', full_name: 'Sample Buyer', is_cixci_admin: false, company_name: 'Kaseory Wireless', entity_name: 'HQ', company_type: 'buyer' },
  initialized: true, loading: false,
})

const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 5_000 } } })
createRoot(document.getElementById('root') as HTMLElement).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <Routes>
        <Route path="/studio/*" element={<StudioApp />} />
        <Route path="*" element={<Navigate to="/studio" replace />} />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
