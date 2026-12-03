import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Box, Button, Chip, CircularProgress, Paper, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'
import EngineeringOutlinedIcon from '@mui/icons-material/EngineeringOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { formatETDate } from '../../lib/formatters'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import { MAINTENANCE_KEY } from '../../components/maintenance/useMaintenance'
import type { MaintenanceState } from '../../stores/maintenanceStore'

const DURATIONS = [{ minutes: 30, label: '30 min' }, { minutes: 60, label: '1 hour' }, { minutes: 120, label: '2 hours' }, { minutes: 240, label: '4 hours' }]
// datetime-local works in the admin's own time zone.
const localInput = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)

export default function MaintenancePanel() {
  const status = useQuery({ queryKey: MAINTENANCE_KEY, queryFn: async () => (await api.get<MaintenanceState>('/maintenance/')).data, refetchInterval: 60_000 })
  if (status.isLoading) return <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress size={28} /></Box>
  if (status.error || !status.data) return <Alert severity="error">{errorText(status.error)}</Alert>
  return <MaintenanceForm key={status.dataUpdatedAt} data={status.data} />
}

function MaintenanceForm({ data }: { data: MaintenanceState }) {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [duration, setDuration] = useState<number | 'custom'>(60)
  const [customEnd, setCustomEnd] = useState(() => localInput(new Date(Date.now() + 2 * 3_600_000)))
  const [message, setMessage] = useState(data.active ? data.message : '')
  const [confirming, setConfirming] = useState(false)
  // Durations count from now; the preview follows the clock.
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 30_000); return () => clearInterval(timer) }, [])
  const endsAt = () => duration === 'custom' ? new Date(customEnd) : new Date(now + duration * 60_000)
  const save = useMutation({
    mutationFn: async (body: { enabled: boolean; ends_at?: string; message?: string }) => (await api.put<MaintenanceState>('/maintenance/', body)).data,
    onSuccess: (result, body) => {
      client.setQueryData(MAINTENANCE_KEY, result)
      setConfirming(false)
      showSnackbar(body.enabled ? `Maintenance is on until ${formatETDate(result.ends_at)}.` : 'Maintenance is off. Everyone can use CIXCI again.', 'success')
    },
    meta: { silent: true },
  })
  const submit = () => save.mutate({ enabled: true, ends_at: isNaN(end.getTime()) ? '' : end.toISOString(), message: message.trim() })
  const busy = save.isPending
  const end = endsAt()
  const endLabel = formatETDate(isNaN(end.getTime()) ? null : end.toISOString())

  return <Stack spacing={2} data-testid="maintenance-panel">
    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: .5, flexWrap: 'wrap', rowGap: 1 }}>
        <EngineeringOutlinedIcon color={data.active ? 'warning' : 'action'} />
        <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>Maintenance mode</Typography>
        <Chip size="small" color={data.active ? 'warning' : 'success'} label={data.active ? `On until ${formatETDate(data.ends_at)}` : 'Off'} />
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        While it is on, vendors, buyers and every API key are blocked and see the message and end time below. CIXCI admins keep full access.
        Vendor and carrier webhooks are still accepted, and scheduled background jobs wait until it ends. It turns off by itself at the end time.
      </Typography>
      {!data.active && data.enabled && data.saved_ends_at && <Alert severity="info" sx={{ mb: 2 }}>The last maintenance window ended by itself at {formatETDate(data.saved_ends_at)}.</Alert>}

      <Typography sx={{ fontWeight: 600, mb: 1 }}>{data.active ? 'Change the end time' : 'How long will it take?'}</Typography>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ mb: 2, alignItems: { sm: 'center' } }}>
        <ToggleButtonGroup exclusive size="small" value={duration} disabled={busy} onChange={(_, value) => value !== null && setDuration(value)} sx={{ flexWrap: 'wrap' }}>
          {DURATIONS.map(option => <ToggleButton key={option.minutes} value={option.minutes}>{option.label}</ToggleButton>)}
          <ToggleButton value="custom">Until…</ToggleButton>
        </ToggleButtonGroup>
        {duration === 'custom' && <TextField type="datetime-local" size="small" label="Ends at (your time)" value={customEnd} disabled={busy}
          onChange={event => setCustomEnd(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />}
      </Stack>
      <TextField fullWidth multiline minRows={2} label="Message for users (optional)" value={message} disabled={busy} sx={{ mb: 1 }}
        onChange={event => setMessage(event.target.value)} placeholder="CIXCI is undergoing scheduled maintenance. Please try again after the time shown." />
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 2 }}>
        {data.active ? 'New end time if you save' : 'Users will see: back by'} {endLabel}.
      </Typography>
      {save.error && <Alert severity="error" sx={{ mb: 2 }}>{errorText(save.error)}</Alert>}

      {confirming
        ? <Alert severity="warning" action={<Stack direction="row" spacing={1}>
            <Button color="inherit" size="small" disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button>
            <Button color="warning" variant="contained" size="small" disabled={busy} onClick={submit}>Yes, turn on</Button>
          </Stack>}>
            Vendors, buyers and every API key will be blocked until {endLabel}. Only CIXCI admins can use the platform during that time.
          </Alert>
        : <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
            {data.active
              ? <>
                  <Button variant="contained" disabled={busy} onClick={submit}>Save new end time</Button>
                  <Button variant="outlined" color="success" disabled={busy} onClick={() => save.mutate({ enabled: false })}>Turn off now</Button>
                </>
              : <Button variant="contained" color="warning" disabled={busy} onClick={() => setConfirming(true)}>Turn on maintenance</Button>}
          </Stack>}
    </Paper>
  </Stack>
}
