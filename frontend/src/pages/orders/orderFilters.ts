// Choices from GET /routing/orders/filter-options/, already limited to the caller's role (TASK-050).
export type OrderFilterOptions = {
  statuses: { value: string; label: string }[]
  attention: boolean
  vendors: { id: string; name: string }[]
  buyers: { id: string; name: string }[]
}

export type DatePreset = 'all' | 'today' | '7d' | '30d' | '90d' | 'custom'

export type OrderFilters = {
  search: string
  statuses: string[]
  datePreset: DatePreset
  from: string
  to: string
  attention: string
  vendor: string
  buyer: string
}

export const EMPTY_ORDER_FILTERS: OrderFilters = {
  search: '', statuses: [], datePreset: 'all', from: '', to: '', attention: '', vendor: '', buyer: '',
}

export const DATE_PRESETS: { value: DatePreset; label: string }[] = [
  { value: 'all', label: 'Any time' },
  { value: 'today', label: 'Today' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: '90d', label: 'Last 90 days' },
  { value: 'custom', label: 'Custom range' },
]

// Day bounds in the viewer's own time zone, the same zone the Placed column is shown in.
const startOfLocalDay = (day: string) => new Date(`${day}T00:00:00`)

export function orderFilterParams(filters: OrderFilters): Record<string, string> {
  const params: Record<string, string> = {}
  if (filters.search.trim()) params.search = filters.search.trim()
  if (filters.statuses.length) params.status = filters.statuses.join(',')
  if (filters.attention) params.attention = filters.attention
  if (filters.vendor) params.vendor_company = filters.vendor
  if (filters.buyer) params.buyer_company = filters.buyer

  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const daysBack = { today: 0, '7d': 6, '30d': 29, '90d': 89 } as Record<string, number>
  if (filters.datePreset in daysBack) {
    const from = new Date(today)
    from.setDate(from.getDate() - daysBack[filters.datePreset])
    params.placed_from = from.toISOString()
  } else if (filters.datePreset === 'custom') {
    if (filters.from) params.placed_from = startOfLocalDay(filters.from).toISOString()
    if (filters.to && !(filters.from && filters.from > filters.to)) {
      const end = startOfLocalDay(filters.to)
      end.setDate(end.getDate() + 1)
      end.setMilliseconds(-1)
      params.placed_to = end.toISOString()
    }
  }
  return params
}

export const hasOrderFilters = (filters: OrderFilters) => Object.keys(orderFilterParams(filters)).length > 0
