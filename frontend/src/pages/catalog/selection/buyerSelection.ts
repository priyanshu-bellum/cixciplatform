import { createContext, useContext } from 'react'

/**
 * The products a buyer team has chosen to add, before adding them (client, 2026-12-22), one list shared by the
 * buyer company on every device. Each one keeps the
 * device it was chosen from (the list's single device filter), and the devices the buyer ticked for it,
 * so every product is added only for its own devices.
 */
export interface SelectionItem {
  id: string
  /** The device in view when it was chosen, used when the product fits it. */
  deviceId: string | null
  /** Devices the buyer ticked; null until the buyer changes them (then the drawer decides). */
  chosen: string[] | null
  /** The teammate who chose it (the list is shared by the buyer company). */
  addedBy?: string
  addedById?: string
  createdAt?: string
  /** The buyer's price when it was chosen, to tell when it changed since. */
  priceAtAdd?: string | null
}

export interface BuyerSelection {
  enabled: boolean
  items: SelectionItem[]
  has: (id: string) => boolean
  toggle: (id: string, deviceId?: string | null) => void
  addMany: (ids: string[], deviceId?: string | null) => void
  remove: (ids: string[]) => void
  clear: () => void
  setChosen: (id: string, deviceIds: string[]) => void
  /** Puts back products just removed (Undo). */
  restore: (items: SelectionItem[]) => void
  expanded: boolean
  setExpanded: (open: boolean) => void
}

const noop = () => {}
export const BuyerSelectionContext = createContext<BuyerSelection>({
  enabled: false, items: [], has: () => false, toggle: noop, addMany: noop, remove: noop, clear: noop,
  setChosen: noop, restore: noop, expanded: false, setExpanded: noop,
})

export const useBuyerSelection = () => useContext(BuyerSelectionContext)

/** A device a chosen product fits (read only API: export-jobs/selection_devices). */
export interface SelectionDevice {
  device_id: string; name: string; added: boolean; added_at: string | null
  launch_date: string | null; device_type: string
}
export interface SelectionProduct {
  product_id: string
  available: boolean
  name: string
  sku: string
  category: string
  stock: 'ok' | 'low' | 'out' | 'unknown'
  inventory_level: number | null
  /** The buyer's price now. */
  price: string | null
  image_url: string | null
  devices: SelectionDevice[]
}

export type SelectionState = 'loading' | 'unavailable' | 'out_of_stock' | 'fits_none' | 'all_added' | 'choose' | 'ready'

/** The devices this product will be added for, and whether it can be added yet. */
export function plan(item: SelectionItem, row: SelectionProduct | undefined): { state: SelectionState; devices: string[] } {
  if (!row) return { state: 'loading', devices: [] }
  if (!row.available) return { state: 'unavailable', devices: [] }
  if (row.stock === 'out') return { state: 'out_of_stock', devices: [] }
  if (!row.devices.length) return { state: 'fits_none', devices: [] }
  const open = row.devices.filter(device => !device.added).map(device => device.device_id)
  if (!open.length) return { state: 'all_added', devices: [] }
  const devices = item.chosen ? item.chosen.filter(id => open.includes(id))
    : item.deviceId && open.includes(item.deviceId) ? [item.deviceId]
      : open.length === 1 ? open : []
  return { state: devices.length ? 'ready' : 'choose', devices }
}

/** The price moved since the product was chosen: [then, now], else null. */
export function priceChange(item: SelectionItem, row: SelectionProduct | undefined): [number, number] | null {
  if (!row?.price || !item.priceAtAdd) return null
  const then = Number(item.priceAtAdd), now = Number(row.price)
  return Number.isFinite(then) && Number.isFinite(now) && Math.abs(then - now) >= 0.005 ? [then, now] : null
}

/** "$5.50" for a price the buyer sees. */
export const money = (value: number) => value.toLocaleString(undefined, { style: 'currency', currency: 'USD' })

/** Chosen by a teammate (not this user) within the last day. */
export function newFromTeammate(item: SelectionItem, userId: string) {
  if (!item.addedById || item.addedById === userId || !item.createdAt) return false
  return Date.now() - new Date(item.createdAt).getTime() < 24 * 3600 * 1000
}

/** "5 min ago" for team activity. */
export function ago(iso?: string) {
  if (!iso) return ''
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  return hours < 24 ? `${hours} h ago` : `${Math.round(hours / 24)} d ago`
}
