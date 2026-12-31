// Marketing Studio data: types and calls for /api/v1/marketing/.
import { useQuery } from '@tanstack/react-query'
import api from '../../lib/apiClient'

export type Network = 'facebook' | 'instagram' | 'linkedin'

export interface StudioStatus {
  role: 'buyer' | 'admin' | 'other'
  available: boolean
  reason?: string
  can?: { view: boolean; create: boolean; approve: boolean; publish: boolean; connect: boolean; brand: boolean }
  ai_available?: boolean
  publishing_configured?: boolean
  networks?: Network[]
  company_name?: string
  entity_name?: string
}

export interface ProductImage { asset_id: string; url: string; width: number | null; height: number | null }
export interface StudioProduct {
  id: string; name: string; sku: string; brand: string; category: string; color: string
  short_description: string; msrp: string | null; devices: string[]; images: ProductImage[]
}

export interface StudioAsset {
  // For a video, media_asset is the MP4 and url is its still picture.
  id: string; kind: 'creative' | 'upload' | 'logo' | 'video'; name: string; media_asset: string; url: string
  is_video: boolean; duration_ms: number
  width: number; height: number; product_ids: string[]; has_design: boolean; updated_at: string; updated_by: string
  design?: unknown
}

export interface Brand {
  brand_name: string; tone: string; voice_notes: string; avoid_words: string[]; hashtags: string[]
  storefront_url_template: string; brand_color: string; logo_asset: string | null; timezone: string
  ai_assist: boolean; version: number
}

export type PostStatus = 'draft' | 'review_required' | 'approved' | 'scheduled' | 'processing' | 'published'
  | 'partially_published' | 'failed' | 'cancelled' | 'status_unknown'

export interface PostResult { network: Network; status: 'published' | 'failed' | 'pending'; post_url: string; error_message: string }
export interface Post {
  id: string; status: PostStatus; goal: string; product_ids: string[]; caption: string; link: string
  show_price: boolean; asset_ids: string[]; assets: StudioAsset[]; networks: Network[]; ai_generated: boolean
  version: number; approved: boolean; approved_by: string; approved_at: string | null
  scheduled_at: string | null; timezone: string; hold_reason: string; published_at: string | null
  created_by: string; created_at: string; updated_at: string; results: PostResult[]; problems?: string[]
}

export interface CaptionVariant { caption: string; hashtags: string[]; warnings: string[] }
export interface AssetUse { drafts: number; held: { id: string; status: PostStatus }[] }
export interface CaptionDraft { id: string; source: 'ai' | 'template'; notice: string; variants: CaptionVariant[]; ai_on: boolean }

export interface Connection { network: Network; state: string; display_name: string; profile_url: string; verified_at: string | null }
export interface Connections { configured: boolean; provider: string; networks: Connection[] }

export const GOALS: { value: string; label: string; hint: string }[] = [
  { value: 'product_awareness', label: 'Show the product', hint: 'What it is and why it is useful' },
  { value: 'compatible_accessories', label: 'Fits your device', hint: 'Lead with the devices it fits' },
  { value: 'accessory_launch', label: 'Now available', hint: 'Announce that you carry it' },
  { value: 'buyer_offer', label: 'Your own offer', hint: 'You write the offer, we shape the post' },
]
export const TONES = ['friendly', 'professional', 'playful', 'bold', 'minimal']
export const NETWORK_LABEL: Record<Network, string> = { facebook: 'Facebook', instagram: 'Instagram', linkedin: 'LinkedIn' }

export const STATUS_LABEL: Record<PostStatus, string> = {
  draft: 'Draft', review_required: 'Needs review', approved: 'Approved', scheduled: 'Scheduled',
  processing: 'Sending', published: 'Published', partially_published: 'Partly published', failed: 'Not published',
  cancelled: 'Cancelled', status_unknown: 'Needs checking',
}

const base = '/marketing'

export const studioApi = {
  status: () => api.get<StudioStatus>(`${base}/status/`).then(r => r.data),
  products: (params: { search?: string; page?: number; ids?: string }) =>
    api.get<{ count: number; page: number; page_size: number; results: StudioProduct[] }>(`${base}/products/`, { params }).then(r => r.data),
  assets: (kind?: string) => api.get<{ results: StudioAsset[] }>(`${base}/assets/`, { params: kind ? { kind } : {} }).then(r => r.data.results),
  asset: (id: string) => api.get<StudioAsset>(`${base}/assets/${id}/`).then(r => r.data),
  saveAsset: (form: FormData, id?: string) =>
    api.post<StudioAsset>(id ? `${base}/assets/${id}/replace/` : `${base}/assets/`, form, { headers: { 'Content-Type': 'multipart/form-data' } }).then(r => r.data),
  deleteAsset: (id: string) => api.delete<{ removed_from_drafts?: number } | ''>(`${base}/assets/${id}/`).then(r => (r.data && r.data.removed_from_drafts) || 0),
  assetUse: (id: string) => api.get<{ used_in: AssetUse }>(`${base}/assets/${id}/`).then(r => r.data.used_in),
  brand: () => api.get<Brand>(`${base}/brand/`).then(r => r.data),
  saveBrand: (body: Partial<Brand>) => api.put<Brand>(`${base}/brand/`, body).then(r => r.data),
  captions: (body: object) => api.post<CaptionDraft>(`${base}/captions/`, body).then(r => r.data),
  posts: () => api.get<{ results: Post[] }>(`${base}/posts/`).then(r => r.data.results),
  post: (id: string) => api.get<Post>(`${base}/posts/${id}/`).then(r => r.data),
  createPost: (body: object) => api.post<Post>(`${base}/posts/`, body).then(r => r.data),
  updatePost: (id: string, body: object) => api.patch<Post>(`${base}/posts/${id}/`, body).then(r => r.data),
  deletePost: (id: string) => api.delete(`${base}/posts/${id}/`),
  postAction: (id: string, name: string, body: object = {}) => api.post<Post>(`${base}/posts/${id}/${name}/`, body).then(r => r.data),
  connections: () => api.get<Connections>(`${base}/connections/`).then(r => r.data),
  refreshConnections: () => api.post<Connections>(`${base}/connections/refresh/`).then(r => r.data),
  link: () => api.post<{ url: string; expires_at: string | null }>(`${base}/connections/link/`).then(r => r.data),
  disconnect: (network: string) => api.post<Connections>(`${base}/connections/disconnect/`, { network }).then(r => r.data),
}

// The menu asks on every page; errors stay quiet (a vendor or admin simply has no studio).
export const useStudioStatus = (enabled: boolean) => useQuery({
  queryKey: ['studio', 'status'], queryFn: studioApi.status, enabled, staleTime: 60_000, retry: false, meta: { silent: true },
})

// Image pixels for the editor come through the API with the user's login, so the canvas can be
// exported (a public cross-site image would taint it).
const bitmaps = new Map<string, Promise<HTMLImageElement>>()
const fromBlob = (blob: Blob) => new Promise<HTMLImageElement>((resolve, reject) => {
  const image = new Image()
  // Decoded here, off the first paint: a picture that is only loaded still stalls the canvas the
  // first time it is drawn.
  image.onload = () => { image.decode().catch(() => undefined).then(() => resolve(image)) }
  image.onerror = () => reject(new Error('The image could not be read.'))
  image.src = URL.createObjectURL(blob)
})
// A post image is at most 1920 pixels on a side; drawing a 4000 pixel original sixty times a
// second while a layer is dragged is what makes an editor stutter.
const WORK_SIDE = 1800
const shrink = async (image: HTMLImageElement) => {
  const side = Math.max(image.naturalWidth, image.naturalHeight)
  if (side <= WORK_SIDE) return image
  const scale = WORK_SIDE / side
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(image.naturalWidth * scale)
  canvas.height = Math.round(image.naturalHeight * scale)
  const ctx = canvas.getContext('2d') as CanvasRenderingContext2D
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
  // WebP keeps the transparency and is written several times faster than PNG (a browser that
  // cannot write it answers with PNG).
  const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/webp', 0.96))
  URL.revokeObjectURL(image.src)
  return blob ? fromBlob(blob) : image
}

const ready = new Map<string, HTMLImageElement>()
/** The picture when it is already here; nothing is fetched. */
export const studioImageNow = (mediaAssetId: string) => ready.get(mediaAssetId)

export const loadStudioImage = (mediaAssetId: string): Promise<HTMLImageElement> => {
  let pending = bitmaps.get(mediaAssetId)
  if (!pending) {
    pending = api.get(`${base}/media/${mediaAssetId}/`, { responseType: 'blob' }).then(response => fromBlob(response.data)).then(shrink)
    pending.then(image => ready.set(mediaAssetId, image)).catch(() => bitmaps.delete(mediaAssetId))
    bitmaps.set(mediaAssetId, pending)
  }
  return pending
}

// Pictures the user is likely to pick next are fetched ahead, two at a time and behind
// everything the page itself asks for, so a click puts them on the canvas at once.
const WARM_AT_ONCE = 2
const waiting: string[] = []
let warming = 0
const warmNext = () => {
  while (warming < WARM_AT_ONCE && waiting.length) {
    const id = waiting.shift() as string
    if (bitmaps.has(id)) continue
    warming += 1
    loadStudioImage(id).catch(() => undefined).then(() => { warming -= 1; warmNext() })
  }
}
export const warmStudioImages = (mediaAssetIds: string[], first = false) => {
  const fresh = mediaAssetIds.filter(id => id && !bitmaps.has(id) && !waiting.includes(id))
  if (!fresh.length) return
  if (first) waiting.unshift(...fresh)
  else waiting.push(...fresh)
  warmNext()
}

// A stored file as an address a <video> or a download link can use.
const files = new Map<string, Promise<string>>()
export const loadStudioFile = (mediaAssetId: string): Promise<string> => {
  let pending = files.get(mediaAssetId)
  if (!pending) {
    pending = api.get(`${base}/media/${mediaAssetId}/`, { responseType: 'blob' }).then(response => URL.createObjectURL(response.data))
    pending.catch(() => files.delete(mediaAssetId))
    files.set(mediaAssetId, pending)
  }
  return pending
}

export const clock = (ms: number) => `${Math.floor(ms / 60000)}:${String(Math.round((ms % 60000) / 1000)).padStart(2, '0')}`

export const errorMessage = (error: unknown, fallback = 'Something went wrong. Try again.') => {
  const data = (error as { response?: { data?: unknown } })?.response?.data as Record<string, unknown> | undefined
  const pick = (value: unknown): string => {
    if (!value) return ''
    if (typeof value === 'string') return value
    if (Array.isArray(value)) return value.map(pick).filter(Boolean).join(' ')
    if (typeof value === 'object') return Object.values(value as object).map(pick).filter(Boolean).join(' ')
    return ''
  }
  return pick(data?.detail) || pick(data?.error) || pick(data) || fallback
}

export const storeLink = (template: string, sku: string) => template ? template.replace('{sku}', encodeURIComponent(sku)) : ''
