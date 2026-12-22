import { useQuery } from '@tanstack/react-query'
import api from '../../../lib/apiClient'
import { useBuyerSelection } from '../selection/buyerSelection'

/** "Add Product" for a buyer on the product page and its related products. */
export interface BuyerAdder {
  /** Puts the product in the buyer's selection, or takes it out again. */
  add: (productId: string) => void
  isAdded: (product: { id: string; exported_date?: string | null }) => boolean
  isSelected: (productId: string) => boolean
  /** The device the buyer is shopping for (opened from a list filtered to one device), if any. */
  deviceId: string | null
}

/**
 * A product is chosen into the selection drawer, with the device in view (BR-EXP-002); the drawer shows
 * the devices it will be added for and adds the whole selection (client, 2026-12-22).
 */
export function useBuyerAddProduct(enabled: boolean, deviceId: string | null = null): BuyerAdder {
  const selection = useBuyerSelection()
  // Added for this device (or for any device when none is in view), including products still waiting in an add job.
  const { data: addedData } = useQuery<{ product_ids: string[] }>({
    queryKey: ['buyer-added-products', deviceId],
    queryFn: () => api.get('/catalog/export-jobs/added_products/', { params: { device_id: deviceId || undefined } }).then(r => r.data),
    enabled,
  })
  const serverAdded = new Set(addedData?.product_ids || [])
  return {
    add: productId => selection.toggle(String(productId), deviceId),
    // `exported_date` on a product read without a device means "added for some device".
    isAdded: product => serverAdded.has(String(product.id)) || (!deviceId && !!product.exported_date),
    isSelected: productId => selection.has(String(productId)),
    deviceId,
  }
}
