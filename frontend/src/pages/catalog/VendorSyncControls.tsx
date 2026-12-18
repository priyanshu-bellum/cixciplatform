import { useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Box, Button, LinearProgress, Paper, Typography } from '@mui/material'
import SyncIcon from '@mui/icons-material/Sync'
import api from '../../lib/apiClient'
import { apiError } from '../../hooks/useCompatibilityOptions'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'

const base = '/catalog/products/'

interface ActiveSync {
  run_id: string
  status: 'queued' | 'running' | 'retrying'
  trigger: string
  started_at: string
  page_index: number
  rows_seen: number
  expected_rows: number | null
  created_count: number
  updated_count: number
  review_count: number
  stock_updated_count: number
  error_count: number
  error_code: string
}

/** The vendor's catalog sync still running (any trigger), polled every 3 seconds while it runs. */
function useVendorSync(vendor: string) {
  return useQuery<{ active: ActiveSync | null }>({
    queryKey: ['vendor-sync-status', vendor],
    queryFn: () => api.get(base + 'vendor-sync-status/', { params: { vendor } }).then(r => r.data),
    enabled: !!vendor,
    refetchInterval: query => (query.state.data?.active ? 3000 : false),
  })
}

/** Starts a full sync; stays disabled while any sync of this vendor runs. */
export function VendorSyncButton({ vendor, busy }: { vendor: string; busy: boolean }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const status = useVendorSync(vendor)
  const running = !!status.data?.active
  const sync = useMutation({
    mutationFn: () => api.post(base + 'vendor-force-sync/', { vendor }),
    onSuccess: () => {
      showSnackbar('Full sync started. Progress shows below; products update as each page is read.', 'success')
      void queryClient.invalidateQueries({ queryKey: ['vendor-sync-status', vendor] })
    },
    onError: error => showSnackbar(apiError(error), 'error'),
  })
  return <Button variant="outlined" color="warning" startIcon={<SyncIcon sx={{ fontSize: 16 }} />}
    disabled={busy || sync.isPending || running || status.isLoading} onClick={() => sync.mutate()}>
    {sync.isPending ? 'Starting…' : running ? 'Syncing…' : '100% Sync'}
  </Button>
}

/** Live progress of the running sync. The vendor sends no total, so the bar measures against the last full sync. */
export function VendorSyncProgress({ vendor }: { vendor: string }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const status = useVendorSync(vendor)
  const active = status.data?.active ?? null
  // When a run this page watched finishes, refresh the audit so the new values show.
  const watched = useRef<string | null>(null)
  useEffect(() => {
    if (active) {
      watched.current = active.run_id
      return
    }
    if (watched.current && status.isSuccess) {
      watched.current = null
      showSnackbar('Vendor sync finished.', 'success')
      for (const key of ['vendor-audit', 'vendor-audit-stats', 'catalog-work-counts', 'vendor-audit-unimported']) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    }
  }, [active, status.isSuccess, queryClient, showSnackbar])

  if (!active) return null
  const percent = active.expected_rows ? Math.min(99, Math.round((active.rows_seen / active.expected_rows) * 100)) : null
  const label = active.status === 'queued' && !active.rows_seen ? 'Waiting to start…'
    : active.status === 'retrying' ? `Vendor did not answer (${active.error_code || 'retrying'}); trying again…`
      : `Reading page ${active.page_index + 1}`
  return <Paper variant="outlined" sx={{ p: 1.5, mb: 2, borderRadius: '12px' }}>
    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, justifyContent: 'space-between', alignItems: 'baseline', mb: 0.75 }}>
      <Typography variant="body2" sx={{ fontWeight: 600 }}>
        {active.trigger === 'manual' ? 'Full sync' : 'Scheduled sync'} in progress · {label}
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
        {active.rows_seen.toLocaleString()}{active.expected_rows ? ` of ~${active.expected_rows.toLocaleString()}` : ''} rows
        {percent !== null ? ` · ${percent}%` : ''} · {active.created_count} new · {active.updated_count} updated · {active.stock_updated_count} stock · {active.review_count} review
      </Typography>
    </Box>
    <LinearProgress variant={percent === null ? 'indeterminate' : 'determinate'} value={percent ?? undefined}
      color={active.status === 'retrying' ? 'warning' : 'primary'} sx={{ height: 6, borderRadius: 3 }} />
  </Paper>
}
