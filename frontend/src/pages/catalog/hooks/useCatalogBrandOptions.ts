import { useQuery } from '@tanstack/react-query'
import api from '../../../lib/apiClient'

export function useCatalogBrandOptions(user: any, deviceId: string, projectionScope = false) {
  // Every role: the brands of the caller's whole catalog, not only the products on the current page.
  const enabled = !!user
  return useQuery<{ brands: string[] }>({
    queryKey: ['catalog-brand-options', user?.id, deviceId, projectionScope],
    enabled,
    queryFn: async () => {
      const response = await api.get('/catalog/products/filter-options/', {
        params: { device_id: deviceId || undefined, projection_scope: projectionScope || undefined },
      })
      return response.data
    },
  })
}
