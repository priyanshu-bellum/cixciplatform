import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import api from '../../../lib/apiClient'
import { BuyerSelectionContext, type BuyerSelection, type SelectionItem } from './buyerSelection'
import { flyToSelection } from './fly'

const KEY = ['buyer-selection']
interface ServerRow {
  product_id: string; device_id: string | null; chosen: string[] | null; added_by: string
  added_by_id?: string; created_at?: string; price_at_add?: string | null
}
type Data = { items: ServerRow[] }

const toItem = (row: ServerRow): SelectionItem => ({
  id: row.product_id, deviceId: row.device_id, chosen: row.chosen, addedBy: row.added_by,
  addedById: row.added_by_id, createdAt: row.created_at, priceAtAdd: row.price_at_add,
})
const legacyKey = (userId: string) => `cixci.buyer.selection.${userId}`

/**
 * The buyer team's selection, kept on the server: one list for the buyer company (entity), the same for every
 * user and on every device (user decision, 2026-12-22). Changes show at once and are saved behind; the list
 * refreshes when the tab gets focus and every 30 seconds, so a teammate's changes arrive.
 */
export default function BuyerSelectionProvider({ userId, enabled, children }: { userId: string; enabled: boolean; children: ReactNode }) {
  const queryClient = useQueryClient()
  const [expanded, setExpanded] = useState(false)
  const { data } = useQuery<Data>({
    queryKey: KEY,
    queryFn: () => api.get('/catalog/buyer-selection/').then(r => r.data),
    enabled,
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  })
  const rows = useMemo(() => data?.items ?? [], [data])

  // Shows the change at once, then stores it; the server's list replaces the guess when it answers.
  const change = (path: string, body: object, guess: (current: ServerRow[]) => ServerRow[]) => {
    void queryClient.cancelQueries({ queryKey: KEY })
    queryClient.setQueryData<Data>(KEY, current => ({ items: guess(current?.items ?? []) }))
    api.post(`/catalog/buyer-selection/${path}/`, body)
      .then(response => queryClient.setQueryData<Data>(KEY, response.data))
      .catch(() => queryClient.invalidateQueries({ queryKey: KEY }))
  }

  // A selection kept in this browser before it moved to the server joins the team's list once.
  const moved = useRef(false)
  useEffect(() => {
    if (!enabled || !data || moved.current) return
    moved.current = true
    let local: SelectionItem[] = []
    try { local = JSON.parse(localStorage.getItem(legacyKey(userId)) || '[]') } catch { /* nothing kept */ }
    try { localStorage.removeItem(legacyKey(userId)) } catch { /* storage unavailable */ }
    if (!Array.isArray(local) || !local.length) return
    const groups = new Map<string, string[]>()
    local.forEach(item => groups.set(item.deviceId || '', [...(groups.get(item.deviceId || '') || []), item.id]))
    void (async () => {
      for (const [deviceId, ids] of groups) {
        await api.post('/catalog/buyer-selection/add/', { product_ids: ids, device_id: deviceId || undefined }).catch(() => null)
      }
      for (const item of local.filter(entry => entry.chosen)) {
        await api.post('/catalog/buyer-selection/choose/', { product_id: item.id, device_ids: item.chosen }).catch(() => null)
      }
      await queryClient.invalidateQueries({ queryKey: KEY })
    })()
  }, [enabled, data, userId, queryClient])

  const value = useMemo<BuyerSelection>(() => {
    const has = (id: string) => rows.some(row => row.product_id === id)
    const add = (ids: string[], deviceId: string | null) => {
      // What was clicked flies into the card (a single add from a card or the product page).
      if (ids.length === 1) flyToSelection(document.activeElement)
      change('add', { product_ids: ids, device_id: deviceId || undefined },
        current => [...current, ...ids.filter(id => !current.some(row => row.product_id === id))
          .map(id => ({ product_id: id, device_id: deviceId, chosen: null, added_by: '', added_by_id: userId, created_at: new Date().toISOString() }))])
    }
    // An emptied selection closes the card, so the next product starts with it closed.
    const remove = (ids: string[]) => {
      if (rows.every(row => ids.includes(row.product_id))) setExpanded(false)
      change('remove', { product_ids: ids }, current => current.filter(row => !ids.includes(row.product_id)))
    }
    return {
      enabled,
      items: rows.map(toItem),
      expanded,
      setExpanded,
      has,
      toggle: (id, deviceId = null) => (has(id) ? remove([id]) : add([id], deviceId)),
      addMany: (ids, deviceId = null) => add(ids, deviceId),
      remove,
      clear: () => { setExpanded(false); change('clear', {}, () => []) },
      setChosen: (id, deviceIds) => change('choose', { product_id: id, device_ids: deviceIds },
        current => current.map(row => (row.product_id === id ? { ...row, chosen: deviceIds } : row))),
      restore: back => {
        const groups = new Map<string, string[]>()
        back.forEach(item => groups.set(item.deviceId || '', [...(groups.get(item.deviceId || '') || []), item.id]))
        queryClient.setQueryData<Data>(KEY, current => ({ items: [...(current?.items ?? []), ...back
          .filter(item => !(current?.items ?? []).some(row => row.product_id === item.id))
          .map(item => ({ product_id: item.id, device_id: item.deviceId, chosen: item.chosen, added_by: item.addedBy || '',
            added_by_id: item.addedById, created_at: item.createdAt, price_at_add: item.priceAtAdd }))] }))
        void (async () => {
          for (const [deviceId, ids] of groups) {
            await api.post('/catalog/buyer-selection/add/', { product_ids: ids, device_id: deviceId || undefined }).catch(() => null)
          }
          for (const item of back.filter(entry => entry.chosen)) {
            await api.post('/catalog/buyer-selection/choose/', { product_id: item.id, device_ids: item.chosen }).catch(() => null)
          }
          await queryClient.invalidateQueries({ queryKey: KEY })
        })()
      },
    }
    // `change` only uses the stable query client.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, rows, expanded, userId])

  return <BuyerSelectionContext.Provider value={value}>{children}</BuyerSelectionContext.Provider>
}
