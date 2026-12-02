// Human-readable errors. The backend wraps every error as { error, status_code, detail }, where
// detail may be a string, a list or { field: [messages] }. Never render it raw: an object
// crashes React (#31) and field codes such as compatible_watch_case_size mean nothing to a user.

// Field codes the backend uses, in the words the screens use.
const FIELD_LABELS: Record<string, string> = {
  compatible_charging_interface: 'Charging Interface', headphone_jack_compatibility: 'Headphone Jack',
  bluetooth_compatibility: 'Bluetooth', wireless_charging_compatibility: 'Wireless Charging',
  storage_expansion_compatibility: 'Storage Expansion', memory_capacity: 'Memory Capacity',
  maximum_supported_storage: 'Maximum Supported Storage', compatible_watch_case_size: 'Watch Case Size',
  vendor_wholesale_price_amount: 'Vendor wholesale price', vendor_wholesale_price_currency: 'Wholesale currency',
  msrp: 'MSRP', map_price: 'MAP price', sale_price: 'Sale price', product_category: 'Category',
  product_category_override: 'Category', compatible_device_types: 'Device types', compatibility_mode: 'Compatibility',
  eligible_device_types: 'Eligible device types', accessory_fields: 'Compatibility fields',
  compatibility_rules: 'Compatibility rules', launch_date: 'Launch date', eol_date: 'EOL date',
  system_color: 'System color', system_colors: 'System colors', brand_reference: 'Brand', device_ids: 'Devices',
  primary_image_reference: 'Primary image', media_readiness: 'Images', inventory_level: 'Inventory',
  field_name: 'Field', vendor_company_reference: 'Vendor', company_scope_reference: 'Company',
}
// Keys that only group messages; their name adds nothing for the reader.
const GROUP_KEYS = new Set(['detail', 'non_field_errors', 'error', 'errors', 'message', 'messages', '__all__'])

const label = (code: string) => FIELD_LABELS[code] || (code.charAt(0).toUpperCase() + code.slice(1)).replace(/_/g, ' ')

// "Choose the matching operation for compatible_watch_case_size." → "… for Watch Case Size."
export const humanize = (text: string) => text.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/g, code => FIELD_LABELS[code] || code.replace(/_/g, ' '))

// Framework defaults rewritten for people.
const plain = (text: string) => /^The fields .+ must make a unique set\.?$/.test(text) ? 'This value already exists.'
  : /^.+ with this .+ already exists\.?$/.test(text) ? 'This value already exists.'
  : humanize(text)

const flatten = (value: unknown): string[] => {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return []
  if (typeof value === 'string' || typeof value === 'number') return [plain(String(value))]
  if (Array.isArray(value)) return value.flatMap(flatten)
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>).flatMap(([key, item]) => {
      // Machine details next to the message (e.g. media_readiness.issues) are not for the reader.
      if (['status_code', 'is_ready', 'issues', 'code'].includes(key)) return []
      const messages = flatten(item)
      return GROUP_KEYS.has(key) || /^\d+$/.test(key) ? messages : messages.map(message => `${label(key)}: ${message}`)
    })
  }
  return [String(value)]
}

/** A readable message for any API/network error. */
export function errorText(error: unknown, fallback = 'The request could not be completed.'): string {
  const response = (error as { response?: { data?: unknown; status?: number } })?.response
  const data = response?.data as Record<string, unknown> | string | undefined
  let messages: string[] = []
  if (typeof data === 'string') messages = /^\s*</.test(data) ? [] : [humanize(data)]  // an HTML error page is not a message
  else if (data && typeof data === 'object') {
    // Unwrap the handler's envelope; older endpoints answer { error: '...' } directly.
    const body = 'detail' in data ? data.detail : typeof data.error === 'string' ? data.error : data
    messages = flatten(body)
  }
  if (!messages.length && response?.status) {
    messages = [response.status >= 500 ? 'The server had a problem. Try again in a moment.'
      : response.status === 403 ? 'You do not have permission to do this.'
      : response.status === 404 ? 'The item was not found. It may have been removed.' : '']
      .filter(Boolean)
  }
  if (!messages.length) {
    const message = (error as { message?: string })?.message
    if (message === 'Network Error') messages = ['The server could not be reached. Check the connection and try again.']
    else if (message && !/^Request failed with status code/.test(message)) messages = [message]
  }
  return [...new Set(messages)].join(' ') || fallback
}

// Vendor API sync and commerce codes (backend integration/catalog_transport.py, catalog_sync.py).
const SYNC_ERRORS: Record<string, string> = {
  AUTHENTICATION_FAILED: 'The vendor API rejected the saved credentials. Update the API key or token.',
  ACCESS_DENIED: 'The vendor API refused access for these credentials.',
  RATE_LIMITED: 'The vendor API asked us to slow down. The sync will retry automatically.',
  PROVIDER_UNAVAILABLE: 'The vendor API is temporarily unavailable. The sync will retry automatically.',
  PROVIDER_REJECTED: 'The vendor API rejected the request. Check the connection settings.',
  PROVIDER_REPORTED_FAILURE: 'The vendor API answered with a failure flag.',
  NETWORK_UNAVAILABLE: 'The vendor API could not be reached. The sync will retry automatically.',
  RESPONSE_TIMEOUT: 'The vendor API took too long to answer. The sync will retry automatically.',
  RESPONSE_TOO_LARGE: 'The vendor API response was too large to process. Lower the page size.',
  INVALID_JSON: 'The vendor API did not return valid JSON.',
  INVALID_RESPONSE_TYPE: 'The vendor API did not return JSON.',
  INVALID_PAGE_SHAPE: 'The vendor response does not match the configured items path or page size.',
  INVALID_PAGINATION: 'The vendor response is missing a valid next-page value. Check the pagination settings.',
  INVALID_WATERMARK: 'The vendor response has an invalid "updated since" value.',
  PAGINATION_LOOP: 'The vendor API returned the same page twice, so the sync stopped.',
  PAGE_IMPORT_FAILED: 'A page of the vendor feed could not be imported. The sync will retry automatically.',
  DAILY_BUDGET_REACHED: "Today's request limit for this vendor is used up. The sync continues after the daily reset.",
  REQUEST_BUDGET_REACHED: 'The per-minute request limit was reached. The sync continues shortly.',
  CONFIGURATION_REQUIRED: 'The connection settings are incomplete or invalid. Review Connection & Mapping.',
  CONFIGURING_ADMIN_REQUIRED: 'The admin who configured this connection is no longer active. Save the connection again.',
  CONNECTION_CHANGED: 'The connection was changed or retired while syncing, so this run stopped.',
  ADMIN_CANCELLED: 'An admin cancelled this sync.',
  UNSAFE_ENDPOINT: 'The endpoint address is not allowed. Use a public HTTPS address.',
  INVALID_AUTH_HEADER: 'The authentication header name is not valid.',
  QUEUE_UNAVAILABLE: 'The background worker queue is unavailable. Start the worker and try again.',
}

/** Readable text for a sync/integration error code; unknown codes become plain words. */
export function syncErrorText(code?: string | null): string {
  if (!code) return ''
  return SYNC_ERRORS[code] || (code.charAt(0) + code.slice(1).toLowerCase()).replace(/_/g, ' ') + '.'
}
