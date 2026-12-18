import { humanize } from '../../lib/apiErrors'
export type AuditStatus = 'review' | 'no_devices' | 'no_image' | 'ok' | 'new'
// List filters: row statuses plus Draft products and vendor rows that never became a product
export type AuditFilter = AuditStatus | 'draft' | 'not_imported'
export interface ReviewIssue { code?: string; field?: string; message?: string }
export interface UnimportedRow {
  id: string; external_id: string; sku: string; name: string; brand: string; vendor_category: string
  image: string; review_errors: ReviewIssue[]; last_seen_at: string
}
// explicit: selected model by model; false means the match is derived from Feature or Universal rules
export interface AuditDevice { device_id?: string; id?: string; name: string; model_number?: string; explicit?: boolean }
export interface AuditUser { id: string; is_cixci_admin?: boolean }
export interface AuditConfig { id?: string; field_name: string; value: string; status: string;
  compatibility_mode?: string; eligible_device_types?: string[]; accessory_fields?: string[]; compatibility_rules?: Record<string, unknown> }
export interface AuditVendor { id: string; name: string; display_name?: string }
export interface CatalogDevice { id: string; name: string; display_name?: string; manufacturer_name?: string; manufacturer?: string | { name: string }; device_type?: string }
export interface LastSyncInfo {
  completed_at: string | null; created_count: number; updated_count: number
  review_count: number; rows_seen: number; stock_updated_count?: number
}
export interface AuditStats {
  total: number; active: number; mapped: number; unmapped: number; review_products: number
  review_required: number; no_image: number; unlinked_review_required?: number
  new_count?: number; not_imported?: number; draft?: number
  last_sync?: LastSyncInfo | null
  brands: { brand_reference_id: string; brand_reference__name: string }[]
  categories?: string[]
  category_counts?: { name: string; count: number }[]
}
export interface AuditPage { count: number; next: string | null; previous: string | null; results: AuditProduct[] }
export interface AuditWriteBody extends Record<string, unknown> { device_ids?: string[]; update_type?: 'add' | 'replace' | 'remove' }
export interface AuditWriteResult { device_count?: number; unapplied_device_ids?: string[]; pending_device_ids?: string[];
  protected_device_ids?: string[]; failures?: { product_id: string; sku?: string; errors: unknown }[];
  results?: { product_id: string; unapplied_device_ids?: string[]; pending_device_ids?: string[]; protected_device_ids?: string[] }[] }
export type AuditSubmit = (path: string, body: AuditWriteBody, method?: 'post' | 'patch') => void
export interface LiveSearchResult {
  sku: string; external_id: string; name: string; brand: string; category: string
  in_system: boolean; not_imported_reasons?: ReviewIssue[]; payload: Record<string, unknown>
}
export interface AuditProduct {
  id: string; name: string; sku: string; brand: string; brand_reference?: string
  product_category: string; product_category_override?: string; system_color: string; system_colors?: string[]
  status: string; compatibility_mode: string; name_override?: string | null; color?: string | null
  field_overrides?: Record<string, string>; compatible_watch_case_size?: string
  primary_image_url?: string; media_references?: unknown[]; vendor_payload: Record<string, unknown>; audit_status: AuditStatus
  has_image?: boolean
  vendor_values?: Record<string, unknown>
  review_errors: ReviewIssue[]
  device_assertions: AuditDevice[]; payload_devices: { name: string }[]; payload_images: string[]
  payload_category: string; msrp: string; vendor_wholesale_price_amount: string; inventory_level: number
  created_at?: string
}
export const auditLabels: Record<AuditStatus, string> = {
  review: 'Review Required', no_devices: 'No Devices', no_image: 'No Image', ok: 'OK', new: 'New',
}
export const auditColors = { review: 'error', no_devices: 'warning', no_image: 'warning', ok: 'success', new: 'info' } as const
export const filterLabels: Record<AuditFilter, string> = { ...auditLabels, draft: 'Draft', not_imported: 'Not imported' }
export const filterColors = { ...auditColors, draft: 'warning', not_imported: 'error' } as const
// Readable review reasons: the server's message when it has one, otherwise code and field
const issueText: Record<string, string> = {
  COMPATIBILITY_ANSWER_REQUIRED: 'Category needs a compatibility answer the vendor does not send',
  MEDIA_REVIEW_REQUIRED: 'Images still being processed or need review', NO_VENDOR_IMAGE: 'Vendor feed lists no image; saved as a Draft',
  MISSING_DEVICE_REVIEW: 'Names a device that is not in the Device Catalog',
  CATEGORY_MAPPING_REQUIRED: 'Vendor category is not mapped to a CIXCI category', MSRP_REQUIRED: 'MSRP missing',
  BRAND_RELATIONSHIP_REQUIRED: 'Brand relationship not approved', COMPATIBILITY_REVIEW_REQUIRED: 'Compatibility declaration needs review',
}
export const describeIssue = (issue: ReviewIssue) => {
  const field = issue.field ? humanize(issue.field) : ''
  if (issue.message) return field ? `${field}: ${humanize(issue.message)}` : humanize(issue.message)
  return issueText[issue.code || ''] ? `${issueText[issue.code || '']}${field ? ` (${field})` : ''}` : `${issue.code || 'Issue'}${field ? ` — ${field}` : ''}`
}
// The importer's rule steps (backend vendor_audit.IMPORT_STEPS); used to group held rows by reason
export type ImportStepKey = 'identity' | 'brand' | 'category' | 'launch_date' | 'prices' | 'compatibility' | 'images' | 'other'
export const importStepLabels: Record<ImportStepKey, string> = {
  identity: 'Vendor identity', brand: 'Brand', category: 'Category', launch_date: 'Launch date', prices: 'Prices',
  compatibility: 'Compatibility', images: 'Images', other: 'Other checks',
}
export const issueStep = (issue: ReviewIssue): ImportStepKey => {
  const code = issue.code || '', field = issue.field || ''
  if (['REQUIRED_FIELD', 'REMOTE_ID_REQUIRED', 'CONFLICTING_DUPLICATE', 'CONFLICTING_SKU_IDENTITY', 'OFFER_ALREADY_MANAGED', 'SKU_CHANGE_REQUIRES_REVIEW', 'REMOTE_ID_CHANGED_REQUIRES_REVIEW'].includes(code)) return 'identity'
  if (['BRAND_RELATIONSHIP_REQUIRED', 'BRAND_CHANGE_REQUIRES_REVIEW'].includes(code) || ['brand', 'brand_reference'].includes(field)) return 'brand'
  if (['CATEGORY_MAPPING_REQUIRED', 'CATEGORY_MAPPING_CONFLICT'].includes(code) || ['product_category', 'compatibility_mode', 'compatible_device_types'].includes(field)) return 'category'
  if (field === 'launch_date') return 'launch_date'
  if (code === 'MSRP_REQUIRED' || ['msrp', 'vendor_wholesale_price_amount', 'map_price', 'sale_price'].includes(field)) return 'prices'
  if (['COMPATIBILITY_ANSWER_REQUIRED', 'COMPATIBILITY_REVIEW_REQUIRED', 'MISSING_DEVICE_REVIEW'].includes(code)) return 'compatibility'
  if (code === 'MEDIA_REVIEW_REQUIRED' || code === 'NO_VENDOR_IMAGE') return 'images'
  return 'other'
}
export interface ImportStep { key: ImportStepKey; label: string; status: 'ok' | 'info' | 'draft' | 'blocked'; issues: ReviewIssue[]; help: string }
export interface ImportCheck {
  source_id: string; would_create: boolean; status_after_import: string | null; steps: ImportStep[]; categories: string[]
  vendor_values: Record<string, string | number | null>
}
// Every CIXCI image of a product: the primary first, then the remaining media references
export const productImages = (product: Pick<AuditProduct, 'primary_image_url' | 'media_references'>) => {
  const strip = (url: string) => url.replace(/^(https?:\/\/[^/]+)/, '')
  const seen = new Set<string>(); const list: string[] = []
  const push = (url: string) => { if (url && !seen.has(strip(url))) { seen.add(strip(url)); list.push(url) } }
  push(product.primary_image_url || '')
  for (const ref of product.media_references || []) {
    if (typeof ref === 'string') push(ref)
    else if (ref && typeof ref === 'object') push(String((ref as { url?: string }).url || (ref as { storage_key?: string }).storage_key || ''))
  }
  return list
}
export const deviceId = (device: AuditDevice) => device.device_id || device.id || ''
// A model picker starts from explicit selections only: sending rule-derived matches
// back would store them as manual choices that no later rule change can remove.
export const explicitDevices = (devices?: AuditDevice[]) => (devices || []).filter(device => device.explicit !== false)
export const normalizeLabel = (name: string) => String(name || '').trim().replace(/\s+/g, ' ').toLowerCase()
export const responseRows = <T,>(data: unknown): T[] => {
  if (Array.isArray(data)) return data as T[]
  if (data && typeof data === 'object' && 'results' in data && Array.isArray(data.results)) return data.results as T[]
  return []
}
export const comparable = (value: unknown) => Array.isArray(value)
  ? value.map(item => normalizeLabel(String(item))).sort().join('|') : normalizeLabel(String(value ?? ''))
