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
  expanded: boolean
  setExpanded: (open: boolean) => void
}

const noop = () => {}
export const BuyerSelectionContext = createContext<BuyerSelection>({
  enabled: false, items: [], has: () => false, toggle: noop, addMany: noop, remove: noop, clear: noop,
  setChosen: noop, expanded: false, setExpanded: noop,
})

export const useBuyerSelection = () => useContext(BuyerSelectionContext)

/** A device a chosen product fits (read only API: export-jobs/selection_devices). */
export interface SelectionDevice { device_id: string; name: string; added: boolean; added_at: string | null }
export interface SelectionProduct {
  product_id: string
  available: boolean
  name: string
  sku: string
  image_url: string | null
  devices: SelectionDevice[]
}

export type SelectionState = 'loading' | 'unavailable' | 'fits_none' | 'all_added' | 'choose' | 'ready'

/** The devices this product will be added for, and whether it can be added yet. */
export function plan(item: SelectionItem, row: SelectionProduct | undefined): { state: SelectionState; devices: string[] } {
  if (!row) return { state: 'loading', devices: [] }
  if (!row.available) return { state: 'unavailable', devices: [] }
  if (!row.devices.length) return { state: 'fits_none', devices: [] }
  const open = row.devices.filter(device => !device.added).map(device => device.device_id)
  if (!open.length) return { state: 'all_added', devices: [] }
  const devices = item.chosen ? item.chosen.filter(id => open.includes(id))
    : item.deviceId && open.includes(item.deviceId) ? [item.deviceId]
      : open.length === 1 ? open : []
  return { state: devices.length ? 'ready' : 'choose', devices }
}
