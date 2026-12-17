import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import api from '../../../lib/apiClient'
import { errorText } from '../../../lib/apiErrors'

/** Adds one product to the buyer's products (product page and its related products). */
export interface BuyerAdder {
  add: (productId: string) => void
  /** Add for these devices (the device picker). */
  addFor: (productId: string, deviceIds: string[]) => void
  addingId: string | null
  isAdded: (product: { id: string; exported_date?: string | null }) => boolean
  /** The device the buyer is shopping for (opened from a list filtered to one device), if any. */
  deviceId: string | null
  /** Product whose device picker is open (no device to shop for yet). */
  picking: string | null
  closePicker: () => void
  error: string
  clearError: () => void
}

/**
 * A product is added for the device the buyer is shopping accessories for, and only that device
 * goes out as its compatibility (BR-EXP-002). With no device in view the buyer picks the devices.
 */
export function useBuyerAddProduct(enabled: boolean, deviceId: string | null = null): BuyerAdder {
  const queryClient = useQueryClient()
  // Added for this device (or for any device when none is in view), including products still waiting in an add job.
  const { data: addedData } = useQuery<{ product_ids: string[] }>({
    queryKey: ['buyer-added-products', deviceId],
    queryFn: () => api.get('/catalog/export-jobs/added_products/', { params: { device_id: deviceId || undefined } }).then(r => r.data),
    enabled,
  })
  const serverAdded = new Set(addedData?.product_ids || [])
  // The add job finishes in the background; products added here show as added at once.
  const [added, setAdded] = useState<Set<string>>(() => new Set())
  const [picking, setPicking] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [checking, setChecking] = useState<string | null>(null)
  const mutation = useMutation({
    mutationFn: ({ productId, deviceIds }: { productId: string; deviceIds: string[] }) =>
      api.post('/catalog/export-jobs/create_job/', { product_ids: [productId], device_ids: deviceIds, include_incompatible: false }),
    onMutate: () => setError(''),
    onSuccess: (_response, { productId }) => {
      setAdded(prev => new Set(prev).add(String(productId)))
      setPicking(null)
      for (const key of ['products', 'product', 'product-related', 'buyer-added-products', 'buyer-product-devices', 'export-jobs']) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
    onError: (err, { productId }) => {
      // Already added (or waiting in an add job): show it as added, not as an error.
      if ((err as { response?: { status?: number } })?.response?.status === 409) {
        setAdded(prev => new Set(prev).add(String(productId)))
        setPicking(null)
        return
      }
      setError(errorText(err, 'The product could not be added.'))
    },
  })
  const addFor = (productId: string, deviceIds: string[]) => mutation.mutate({ productId, deviceIds })
  // No device in view: a product that fits one of the buyer's devices is added for it at once;
  // the picker opens only when there is a choice to make.
  const pickOrAdd = async (productId: string) => {
    setChecking(productId)
    try {
      const { devices } = await queryClient.fetchQuery<{ devices: { device_id: string; added: boolean }[] }>({
        queryKey: ['buyer-product-devices', productId],
        queryFn: () => api.get('/catalog/export-jobs/product_devices/', { params: { product_id: productId } }).then(r => r.data),
      })
      if (devices.length === 1 && !devices[0].added) addFor(productId, [devices[0].device_id])
      else setPicking(productId)
    } catch {
      setPicking(productId)
    } finally {
      setChecking(null)
    }
  }
  return {
    add: productId => (deviceId ? addFor(productId, [deviceId]) : void pickOrAdd(productId)),
    addFor,
    addingId: mutation.isPending ? mutation.variables?.productId ?? null : checking,
    // `exported_date` on a product read without a device means "added for some device".
    isAdded: product => added.has(String(product.id)) || serverAdded.has(String(product.id)) || (!deviceId && !!product.exported_date),
    deviceId,
    picking,
    closePicker: () => setPicking(null),
    error,
    clearError: () => setError(''),
  }
}
