import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import api from '../../lib/apiClient'
import { useMaintenanceStore, type MaintenanceState } from '../../stores/maintenanceStore'

export const MAINTENANCE_KEY = ['maintenance']

export function useMaintenance() {
  const refused = useMaintenanceStore(state => state.refused)
  const query = useQuery({
    queryKey: MAINTENANCE_KEY,
    queryFn: async () => (await api.get<MaintenanceState>('/maintenance/')).data,
    // Every visitor checks once a minute, so the screen lifts soon after the window ends.
    refetchInterval: 60_000,
    staleTime: 15_000,
    meta: { silent: true },
  })
  const setRefused = useMaintenanceStore(state => state.setRefused)
  const client = useQueryClient()
  useEffect(() => {
    // A refused API call means maintenance started since the last check.
    if (refused && !query.data?.active) void client.invalidateQueries({ queryKey: MAINTENANCE_KEY })
  }, [refused, query.data?.active, client])
  useEffect(() => { if (query.data && !query.data.active && refused) setRefused(null) }, [query.data, refused, setRefused])
  return query.data?.active ? query.data : refused?.active ? refused : null
}
