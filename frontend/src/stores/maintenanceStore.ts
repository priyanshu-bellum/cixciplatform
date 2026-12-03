import { create } from 'zustand'

export interface MaintenanceState {
  active: boolean
  started_at: string | null
  ends_at: string | null
  message: string
  // Present on GET /maintenance/ only: the saved switch, even after the window ended by itself.
  enabled?: boolean
  saved_ends_at?: string | null
}

interface MaintenanceStore {
  // Set when any API call is refused for maintenance, so the screen appears without waiting for the next poll.
  refused: MaintenanceState | null
  setRefused: (state: MaintenanceState | null) => void
}

export const useMaintenanceStore = create<MaintenanceStore>(set => ({
  refused: null,
  setRefused: refused => set({ refused }),
}))
