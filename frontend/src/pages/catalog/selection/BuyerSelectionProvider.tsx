import { useCallback, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { BuyerSelectionContext, type BuyerSelection, type SelectionItem } from './buyerSelection'

const storageKey = (userId: string) => `cixci.buyer.selection.${userId}`

function load(userId: string): SelectionItem[] {
  try {
    const rows = JSON.parse(localStorage.getItem(storageKey(userId)) || '[]')
    return Array.isArray(rows) ? rows.filter(row => row && typeof row.id === 'string') : []
  } catch { return [] }
}

/** Holds the buyer's selection for the catalog and its product pages; kept in this browser per user. */
export default function BuyerSelectionProvider({ userId, enabled, children }: { userId: string; enabled: boolean; children: ReactNode }) {
  const [items, setItems] = useState<SelectionItem[]>(() => (enabled && userId ? load(userId) : []))
  const [expanded, setExpanded] = useState(false)
  const save = useCallback((update: (rows: SelectionItem[]) => SelectionItem[]) => setItems(rows => {
    const next = update(rows)
    try { localStorage.setItem(storageKey(userId), JSON.stringify(next)) } catch { /* storage unavailable */ }
    return next
  }), [userId])

  const value = useMemo<BuyerSelection>(() => ({
    enabled,
    items,
    expanded,
    setExpanded,
    has: id => items.some(item => item.id === id),
    toggle: (id, deviceId = null) => save(rows => rows.some(item => item.id === id)
      ? rows.filter(item => item.id !== id) : [...rows, { id, deviceId, chosen: null }]),
    addMany: (ids, deviceId = null) => save(rows => {
      const known = new Set(rows.map(item => item.id))
      return [...rows, ...ids.filter(id => !known.has(id)).map(id => ({ id, deviceId, chosen: null }))]
    }),
    remove: ids => save(rows => rows.filter(item => !ids.includes(item.id))),
    clear: () => save(() => []),
    setChosen: (id, deviceIds) => save(rows => rows.map(item => (item.id === id ? { ...item, chosen: deviceIds } : item))),
  }), [enabled, items, expanded, save])

  return <BuyerSelectionContext.Provider value={value}>{children}</BuyerSelectionContext.Provider>
}
