import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link as RouterLink, useLocation, useNavigate } from 'react-router-dom'
import { Alert, Box, Button, Link, Paper, Stack, Typography } from '@mui/material'
import EngineeringOutlinedIcon from '@mui/icons-material/EngineeringOutlined'
import { formatETDate } from '../../lib/formatters'
import { useAuthStore } from '../../stores/authStore'
import type { MaintenanceState } from '../../stores/maintenanceStore'
import { MAINTENANCE_KEY, useMaintenance } from './useMaintenance'

const isPlatformAdmin = (user: { is_cixci_admin?: boolean; company_type?: string } | null) =>
  !!user && (!!user.is_cixci_admin || user.company_type === 'cixci_internal')

function remaining(endsAt: string | null) {
  if (!endsAt) return ''
  const minutes = Math.max(0, Math.round((new Date(endsAt).getTime() - Date.now()) / 60_000))
  if (minutes < 1) return 'any moment now'
  if (minutes < 60) return `in about ${minutes} minute${minutes === 1 ? '' : 's'}`
  const hours = Math.floor(minutes / 60), rest = minutes % 60
  return `in about ${hours} hour${hours === 1 ? '' : 's'}${rest ? ` ${rest} min` : ''}`
}

function MaintenanceScreen({ state, onAdminSignIn }: { state: MaintenanceState; onAdminSignIn: () => void }) {
  const client = useQueryClient()
  const [, tick] = useState(0)
  useEffect(() => { const timer = setInterval(() => tick(value => value + 1), 30_000); return () => clearInterval(timer) }, [])
  return <Box sx={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', p: 2, bgcolor: 'background.default' }}>
    <Paper variant="outlined" sx={{ maxWidth: 520, width: '100%', p: { xs: 3, sm: 4 }, borderRadius: 3, textAlign: 'center' }} data-testid="maintenance-screen">
      <EngineeringOutlinedIcon color="warning" sx={{ fontSize: 56, mb: 1 }} />
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 1 }}>Scheduled maintenance</Typography>
      <Typography color="text.secondary" sx={{ mb: 2.5, whiteSpace: 'pre-line' }}>{state.message}</Typography>
      {state.ends_at && <Alert severity="info" icon={false} sx={{ justifyContent: 'center', mb: 2.5 }}>
        <Typography sx={{ fontWeight: 600 }}>Expected back by {formatETDate(state.ends_at)}</Typography>
        <Typography variant="body2">That is {remaining(state.ends_at)}. This page reopens the platform by itself.</Typography>
      </Alert>}
      <Stack spacing={1.5} sx={{ alignItems: 'center' }}>
        <Button variant="contained" onClick={() => void client.invalidateQueries({ queryKey: MAINTENANCE_KEY })}>Check again</Button>
        <Link component="button" variant="body2" color="text.secondary" onClick={onAdminSignIn}>CIXCI admin sign in</Link>
      </Stack>
    </Paper>
  </Box>
}

/** Vendors, buyers and signed-out visitors see the maintenance screen; CIXCI admins continue. */
export function MaintenanceGate({ children }: { children: React.ReactNode }) {
  const state = useMaintenance()
  const { user, initialized, fetchMe } = useAuthStore()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [adminSignIn, setAdminSignIn] = useState(false)
  const wasActive = useRef(false)
  useEffect(() => {
    // The profile request was refused during maintenance; load it again once the window ends.
    if (wasActive.current && !state && !user && localStorage.getItem('access')) void fetchMe()
    wasActive.current = !!state
  }, [state, user, fetchMe])
  if (!state || !initialized || isPlatformAdmin(user)) return <>{children}</>
  if (adminSignIn && pathname === '/login') return <>{children}</>
  return <MaintenanceScreen state={state} onAdminSignIn={() => { setAdminSignIn(true); navigate('/login') }} />
}

/** Shown to CIXCI admins on every page while maintenance is active. */
export function MaintenanceBanner() {
  const state = useMaintenance()
  if (!state) return null
  return <Alert severity="warning" sx={{ mb: 2 }} data-testid="maintenance-banner"
    action={<Button color="inherit" size="small" component={RouterLink} to="/settings" state={{ tab: 'maintenance' }}>Manage</Button>}>
    <b>Maintenance mode is on</b> until {formatETDate(state.ends_at)}. Vendors, buyers and API keys are blocked; only CIXCI admins can use the platform.
  </Alert>
}
