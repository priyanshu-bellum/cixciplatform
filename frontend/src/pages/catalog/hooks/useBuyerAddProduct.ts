import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import api from '../../../lib/apiClient'
import { errorText } from '../../../lib/apiErrors'

/** Adds one product to the buyer's products straight away (product page and its related products). */
export interface BuyerAdder {
  add: (productId: string) => void
  addingId: string | null
  isAdded: (product: { id: string; exported_date?: string | null }) => boolean
  error: string
  clearError: () => void
}

export function useBuyerAddProduct(enabled: boolean): BuyerAdder {
  const queryClient = useQueryClient()
  // Everything this buyer entity added, for any device, including products still waiting in an add job.
  const { data: addedData } = useQuery<{ product_ids: string[] }>({
    queryKey: ['buyer-added-products', null],
    queryFn: () => api.get('/catalog/export-jobs/added_products/').then(r => r.data),
    enabled,
  })
  const serverAdded = new Set(addedData?.product_ids || [])
  // The add job finishes in the background; products added here show as added at once.
  const [added, setAdded] = useState<Set<string>>(() => new Set())
  const [error, setError] = useState('')
  const mutation = useMutation({
    // Same request as "Add Products" in My Compatibility, for one product and every portfolio device.
    mutationFn: (productId: string) => api.post('/catalog/export-jobs/create_job/', {
      product_ids: [productId],
      include_incompatible: false,
    }),
    onMutate: () => setError(''),
    onSuccess: (_response, productId) => {
      setAdded(prev => new Set(prev).add(String(productId)))
      for (const key of ['products', 'product', 'product-related', 'buyer-added-products', 'export-jobs']) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
    onError: (err, productId) => {
      // Already added (or waiting in an add job): show it as added, not as an error.
      if ((err as { response?: { status?: number } })?.response?.status === 409) {
        setAdded(prev => new Set(prev).add(String(productId)))
        return
      }
      setError(errorText(err, 'The product could not be added.'))
    },
  })
  return {
    add: productId => mutation.mutate(productId),
    addingId: mutation.isPending ? mutation.variables ?? null : null,
    isAdded: product => added.has(String(product.id)) || serverAdded.has(String(product.id)) || !!product.exported_date,
    error,
    clearError: () => setError(''),
  }
}
