import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  TextField, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material'
import PercentOutlinedIcon from '@mui/icons-material/PercentOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { formatETDate } from '../../lib/formatters'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'

type Rate = { id: string; percentage: string; effective_from: string; note: string; created_at: string }
type RateState = { current_percentage: string; default_percentage: string; history: Rate[] }

const RATE_KEY = ['standard-commission-rates']
// datetime-local works in the admin's own time zone.
const localInput = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)

export default function StandardCommissionPanel() {
  const status = useQuery({ queryKey: RATE_KEY, queryFn: async () => (await api.get<RateState>('/pricing/standard-commission-rates/')).data })
  if (status.isLoading) return <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress size={28} /></Box>
  if (status.error || !status.data) return <Alert severity="error">{errorText(status.error)}</Alert>
  return <RateForm data={status.data} />
}

function RateForm({ data }: { data: RateState }) {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [percentage, setPercentage] = useState('')
  const [when, setWhen] = useState<'now' | 'later'>('now')
  const [startsAt, setStartsAt] = useState(() => localInput(new Date(Date.now() + 24 * 3_600_000)))
  const [note, setNote] = useState('')
  const [confirming, setConfirming] = useState(false)
  // "In the future" follows the clock while the panel stays open.
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 30_000); return () => clearInterval(timer) }, [])

  const value = Number(percentage)
  const valid = percentage.trim() !== '' && Number.isFinite(value) && value >= 0 && value < 100
  const start = new Date(startsAt)
  const startValid = when === 'now' || (!isNaN(start.getTime()) && start.getTime() > now)
  const startLabel = when === 'now' ? 'now' : formatETDate(isNaN(start.getTime()) ? null : start.toISOString())

  const save = useMutation({
    mutationFn: async () => (await api.post('/pricing/standard-commission-rates/', {
      percentage: value.toFixed(2), note: note.trim(), ...(when === 'later' ? { effective_from: start.toISOString() } : {}),
    })).data,
    onSuccess: () => {
      client.invalidateQueries({ queryKey: RATE_KEY })
      setConfirming(false); setPercentage(''); setNote('')
      showSnackbar(`Standard Buyer Commission set to ${value.toFixed(2)}% from ${startLabel}.`, 'success')
    },
    meta: { silent: true },
  })
  const busy = save.isPending
  const pending = data.history.filter(row => new Date(row.effective_from).getTime() > now)

  return <Stack spacing={2} data-testid="standard-commission-panel">
    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: .5, flexWrap: 'wrap', rowGap: 1 }}>
        <PercentOutlinedIcon color="action" />
        <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>Standard Buyer Commission</Typography>
        <Chip size="small" color="primary" label={`${data.current_percentage}% of MSRP`} />
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Buyer Wholesale Price = Vendor Wholesale Price + this percentage of MSRP, for every buyer on Standard Buyer Commission.
        Buyers on No Buyer Commission or Custom Buyer Commission are not affected. Only CIXCI admins can see or change this rate;
        vendors and buyers cannot.
      </Typography>
      <Alert severity="info" sx={{ mb: 2 }}>
        A new rate applies to prices calculated from its start time. Orders and invoices already placed keep their price.
        Products a buyer has already exported keep the exported price until the buyer exports them again.
      </Alert>
      {pending.length > 0 && <Alert severity="warning" sx={{ mb: 2 }}>
        Scheduled: {pending.map(row => `${row.percentage}% from ${formatETDate(row.effective_from)}`).join('; ')}.
      </Alert>}

      <Typography sx={{ fontWeight: 600, mb: 1 }}>Set a new rate</Typography>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ mb: 2, alignItems: { sm: 'center' } }}>
        <TextField size="small" label="Percent of MSRP" value={percentage} disabled={busy} sx={{ width: { sm: 180 } }}
          onChange={event => setPercentage(event.target.value)} placeholder={data.current_percentage}
          error={percentage.trim() !== '' && !valid} helperText={percentage.trim() !== '' && !valid ? 'From 0 up to 99.99' : ' '}
          slotProps={{ htmlInput: { inputMode: 'decimal' } }} />
        <ToggleButtonGroup exclusive size="small" value={when} disabled={busy} onChange={(_, next) => next !== null && setWhen(next)} sx={{ mb: { sm: 2.5 } }}>
          <ToggleButton value="now">Starts now</ToggleButton>
          <ToggleButton value="later">Starts at…</ToggleButton>
        </ToggleButtonGroup>
        {when === 'later' && <TextField type="datetime-local" size="small" label="Starts at (your time)" value={startsAt} disabled={busy}
          onChange={event => setStartsAt(event.target.value)} error={!startValid} helperText={startValid ? ' ' : 'Choose a time in the future'}
          slotProps={{ inputLabel: { shrink: true } }} />}
      </Stack>
      <TextField fullWidth size="small" label="Reason or reference (optional)" value={note} disabled={busy} sx={{ mb: 2 }}
        onChange={event => setNote(event.target.value)} />
      {save.error && <Alert severity="error" sx={{ mb: 2 }}>{errorText(save.error)}</Alert>}

      {confirming
        ? <Alert severity="warning" action={<Stack direction="row" spacing={1}>
            <Button color="inherit" size="small" disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button>
            <Button color="warning" variant="contained" size="small" disabled={busy} onClick={() => save.mutate()}>Yes, set {value.toFixed(2)}%</Button>
          </Stack>}>
            Standard Buyer Commission changes from {data.current_percentage}% to {value.toFixed(2)}% starting {startLabel}. This cannot be edited
            afterwards; to change it again, set another rate.
          </Alert>
        : <Button variant="contained" disabled={busy || !valid || !startValid} onClick={() => setConfirming(true)}>Set new rate</Button>}
    </Paper>

    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Typography sx={{ fontWeight: 600, mb: 1 }}>History</Typography>
      {data.history.length === 0
        ? <Typography variant="body2" color="text.secondary">
            No rate has been set here yet. The approved rate of {data.default_percentage}% applies.
          </Typography>
        : <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Rate</TableCell>
                  <TableCell>Starts</TableCell>
                  <TableCell>Reason or reference</TableCell>
                  <TableCell>Saved</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {data.history.map(row => <TableRow key={row.id}>
                  <TableCell>{row.percentage}%</TableCell>
                  <TableCell>{formatETDate(row.effective_from)}</TableCell>
                  <TableCell sx={{ overflowWrap: 'anywhere' }}>{row.note || '—'}</TableCell>
                  <TableCell>{formatETDate(row.created_at)}</TableCell>
                </TableRow>)}
              </TableBody>
            </Table>
          </TableContainer>}
    </Paper>
  </Stack>
}
