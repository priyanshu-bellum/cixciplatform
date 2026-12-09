import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert, Autocomplete, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper,
  Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import HandshakeOutlinedIcon from '@mui/icons-material/HandshakeOutlined'
import NotificationsActiveOutlinedIcon from '@mui/icons-material/NotificationsActiveOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'

type Agreement = {
  id: string; buyer_company_reference: string; buyer_company_name: string; commission_percentage: string
  start_date: string; end_date: string; status: string; note: string; in_force: boolean; days_left: number | null
  expiry_notice_sent_at: string | null
}
type Buyer = { id: string; name: string; buyer_pricing_mode: string }
type AdminUser = { id: string; email: string; name: string }
type Recipients = { user_ids: string[]; admins: AdminUser[]; notice_days: number; sends_to_all_admins: boolean }

const AGREEMENTS_KEY = ['buyer-commission-agreements']
const BUYERS_KEY = ['buyer-commission-agreement-buyers']
const RECIPIENTS_KEY = ['agreement-notice-recipients']
const STATUS_LABEL: Record<string, string> = {
  draft: 'Draft', pending_approval: 'Waiting for approval', approved: 'Approved', rejected: 'Rejected', terminated: 'Terminated',
}
// Agreement dates are calendar days (YYYY-MM-DD), shown as MM-DD-YYYY without a time zone shift.
const day = (value: string) => { const [year, month, date] = value.split('-'); return `${month}-${date}-${year}` }
const isoDay = (date: Date) => new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 10)

function statusChip(row: Agreement) {
  if (row.status === 'approved' && row.in_force) return <Chip size="small" color="success" label="In force" />
  if (row.status === 'approved' && row.days_left === null) return <Chip size="small" label="Expired" />
  if (row.status === 'approved') return <Chip size="small" color="info" label="Approved, not started" />
  if (row.status === 'pending_approval') return <Chip size="small" color="warning" label={STATUS_LABEL[row.status]} />
  return <Chip size="small" label={STATUS_LABEL[row.status] ?? row.status} />
}

export default function BuyerAgreementsPanel() {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [creating, setCreating] = useState(false)
  const [confirm, setConfirm] = useState<{ row: Agreement; action: 'approve' | 'reject' | 'terminate' } | null>(null)
  const agreements = useQuery({ queryKey: AGREEMENTS_KEY, queryFn: async () => (await api.get<Agreement[]>('/pricing/buyer-agreements/')).data })

  const decide = useMutation({
    mutationFn: async ({ row, action }: { row: Agreement; action: string }) =>
      (await api.post(`/pricing/buyer-agreements/${row.id}/${action}/`, {})).data,
    onSuccess: (_, { row, action }) => {
      client.invalidateQueries({ queryKey: AGREEMENTS_KEY })
      setConfirm(null)
      showSnackbar(`Agreement for ${row.buyer_company_name} ${action === 'approve' ? 'approved' : action === 'reject' ? 'rejected' : 'terminated'}.`, 'success')
    },
    meta: { silent: true },
  })

  return <Stack spacing={2} data-testid="buyer-agreements-panel">
    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: .5, flexWrap: 'wrap', rowGap: 1 }}>
        <HandshakeOutlinedIcon color="action" />
        <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700, flexGrow: 1 }}>Custom buyer agreements</Typography>
        <Button variant="contained" size="small" onClick={() => setCreating(true)}>New agreement</Button>
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        A buyer on Custom Buyer Commission is priced at the rate of its approved agreement between the start and end dates.
        When an agreement ends and is not renewed, the buyer's orders continue at the Standard Buyer Commission rate. An approved
        agreement cannot be edited: add a new agreement to renew it, or terminate it to end it early.
      </Typography>
      {agreements.isLoading && <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}><CircularProgress size={28} /></Box>}
      {agreements.error && <Alert severity="error">{errorText(agreements.error)}</Alert>}
      {agreements.data && (agreements.data.length === 0
        ? <Typography variant="body2" color="text.secondary">
            No agreement has been recorded. A Custom buyer without any agreement keeps the percentage saved on its company.
          </Typography>
        : <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Buyer</TableCell>
                  <TableCell>Rate</TableCell>
                  <TableCell>Start</TableCell>
                  <TableCell>End</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Days left</TableCell>
                  <TableCell>Note</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {agreements.data.map(row => <TableRow key={row.id}>
                  <TableCell>{row.buyer_company_name || '—'}</TableCell>
                  <TableCell>{row.commission_percentage}%</TableCell>
                  <TableCell>{day(row.start_date)}</TableCell>
                  <TableCell>{day(row.end_date)}</TableCell>
                  <TableCell>{statusChip(row)}</TableCell>
                  <TableCell>
                    {row.days_left === null ? '—' : <Typography variant="body2" component="span"
                      color={row.days_left <= 60 ? 'warning.main' : 'text.primary'} sx={{ fontWeight: row.days_left <= 60 ? 700 : 400 }}>
                      {row.days_left}{row.expiry_notice_sent_at ? ' (notice sent)' : ''}
                    </Typography>}
                  </TableCell>
                  <TableCell sx={{ overflowWrap: 'anywhere', maxWidth: 240 }}>{row.note || '—'}</TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    {(row.status === 'pending_approval' || row.status === 'draft') && <>
                      <Button size="small" onClick={() => setConfirm({ row, action: 'approve' })}>Approve</Button>
                      <Button size="small" color="inherit" onClick={() => setConfirm({ row, action: 'reject' })}>Reject</Button>
                    </>}
                    {row.status === 'approved' && row.days_left !== null &&
                      <Button size="small" color="error" onClick={() => setConfirm({ row, action: 'terminate' })}>Terminate</Button>}
                  </TableCell>
                </TableRow>)}
              </TableBody>
            </Table>
          </TableContainer>)}
    </Paper>

    <NoticeRecipients />

    {creating && <CreateAgreementDialog onClose={() => setCreating(false)} />}

    <Dialog open={confirm !== null} onClose={() => !decide.isPending && setConfirm(null)} maxWidth="xs" fullWidth>
      {confirm && <>
        <DialogTitle>{confirm.action === 'approve' ? 'Approve agreement' : confirm.action === 'reject' ? 'Reject agreement' : 'Terminate agreement'}</DialogTitle>
        <DialogContent>
          <Typography variant="body2">
            {confirm.row.buyer_company_name}: {confirm.row.commission_percentage}% of MSRP, {day(confirm.row.start_date)} to {day(confirm.row.end_date)}.
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {confirm.action === 'approve' && 'Once approved, the rate and dates cannot be edited. The rate applies while the buyer is on Custom Buyer Commission.'}
            {confirm.action === 'reject' && 'A rejected agreement never applies and cannot be approved later.'}
            {confirm.action === 'terminate' && 'The agreement ends now. Unless another agreement is in force, the buyer is priced at the Standard Buyer Commission rate. Orders already placed keep their price.'}
          </Typography>
          {decide.error && <Alert severity="error" sx={{ mt: 2 }}>{errorText(decide.error)}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button color="inherit" disabled={decide.isPending} onClick={() => { decide.reset(); setConfirm(null) }}>Cancel</Button>
          <Button variant="contained" color={confirm.action === 'approve' ? 'primary' : 'error'} disabled={decide.isPending}
            onClick={() => decide.mutate(confirm)}>
            {confirm.action === 'approve' ? 'Approve' : confirm.action === 'reject' ? 'Reject' : 'Terminate'}
          </Button>
        </DialogActions>
      </>}
    </Dialog>
  </Stack>
}

function CreateAgreementDialog({ onClose }: { onClose: () => void }) {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const buyers = useQuery({ queryKey: BUYERS_KEY, queryFn: async () => (await api.get<{ buyers: Buyer[] }>('/pricing/buyer-agreements/buyers/')).data.buyers })
  const [buyerId, setBuyerId] = useState('')
  const [percentage, setPercentage] = useState('')
  const [startDate, setStartDate] = useState(() => isoDay(new Date()))
  const [endDate, setEndDate] = useState(() => { const next = new Date(); next.setFullYear(next.getFullYear() + 1); return isoDay(next) })
  const [note, setNote] = useState('')

  const value = Number(percentage)
  const rateValid = percentage.trim() !== '' && Number.isFinite(value) && value >= 0 && value < 100
  const datesValid = startDate !== '' && endDate !== '' && endDate >= startDate
  const buyer = buyers.data?.find(row => row.id === buyerId)

  const save = useMutation({
    mutationFn: async () => (await api.post('/pricing/buyer-agreements/', {
      buyer_company_reference: buyerId, commission_percentage: value.toFixed(2), start_date: startDate, end_date: endDate, note: note.trim(),
    })).data,
    onSuccess: () => {
      client.invalidateQueries({ queryKey: AGREEMENTS_KEY })
      showSnackbar('Agreement saved. Approve it to make it apply.', 'success')
      onClose()
    },
    meta: { silent: true },
  })
  const busy = save.isPending

  return <Dialog open onClose={() => !busy && onClose()} maxWidth="sm" fullWidth>
    <DialogTitle>New custom buyer agreement</DialogTitle>
    <DialogContent>
      <Stack spacing={2} sx={{ mt: 1 }}>
        {buyers.error && <Alert severity="error">{errorText(buyers.error)}</Alert>}
        <TextField select size="small" label="Buyer" value={buyerId} disabled={busy || buyers.isLoading} onChange={event => setBuyerId(event.target.value)}>
          {(buyers.data ?? []).map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField>
        {buyer && buyer.buyer_pricing_mode !== 'custom' && <Alert severity="warning">
          {buyer.name} is not on Custom Buyer Commission. The agreement can be saved and approved, but its rate applies only while the
          buyer's Pricing Mode is Custom (Settings, Companies).
        </Alert>}
        <TextField size="small" label="Percent of MSRP" value={percentage} disabled={busy} onChange={event => setPercentage(event.target.value)}
          error={percentage.trim() !== '' && !rateValid} helperText={percentage.trim() !== '' && !rateValid ? 'From 0 up to 99.99' : ' '}
          slotProps={{ htmlInput: { inputMode: 'decimal' } }} />
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField fullWidth type="date" size="small" label="Start date" value={startDate} disabled={busy}
            onChange={event => setStartDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
          <TextField fullWidth type="date" size="small" label="End date (last day at this rate)" value={endDate} disabled={busy}
            onChange={event => setEndDate(event.target.value)} error={!datesValid} helperText={datesValid ? ' ' : 'On or after the start date'}
            slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
        <TextField size="small" label="Note or reference (optional)" value={note} disabled={busy} onChange={event => setNote(event.target.value)} />
        {save.error && <Alert severity="error">{errorText(save.error)}</Alert>}
      </Stack>
    </DialogContent>
    <DialogActions>
      <Button color="inherit" disabled={busy} onClick={onClose}>Cancel</Button>
      <Button variant="contained" disabled={busy || !buyerId || !rateValid || !datesValid} onClick={() => save.mutate()}>Save for approval</Button>
    </DialogActions>
  </Dialog>
}

function NoticeRecipients() {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const state = useQuery({ queryKey: RECIPIENTS_KEY, queryFn: async () => (await api.get<Recipients>('/pricing/agreement-notice-recipients/')).data })
  const [draft, setDraft] = useState<AdminUser[] | null>(null)

  const save = useMutation({
    mutationFn: async (users: AdminUser[]) => (await api.put<Recipients>('/pricing/agreement-notice-recipients/', { user_ids: users.map(user => user.id) })).data,
    onSuccess: data => {
      client.setQueryData(RECIPIENTS_KEY, data)
      setDraft(null)
      showSnackbar('Notice recipients saved.', 'success')
    },
    meta: { silent: true },
  })

  const data = state.data
  const selected = draft ?? (data ? data.admins.filter(user => data.user_ids.includes(user.id)) : [])
  return <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: .5 }}>
      <NotificationsActiveOutlinedIcon color="action" />
      <Typography sx={{ fontWeight: 600 }}>Notice recipients</Typography>
    </Stack>
    <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
      {data?.notice_days ?? 60} days before an approved agreement ends, the buyer's company admins and these CIXCI admins get a
      notification and an email. While nobody is chosen, every CIXCI admin gets it. No notice is sent when a renewal that
      starts the next day is already approved.
    </Typography>
    {state.isLoading && <CircularProgress size={24} />}
    {state.error && <Alert severity="error">{errorText(state.error)}</Alert>}
    {data && <Stack spacing={1.5}>
      <Autocomplete multiple size="small" options={data.admins} value={selected} disabled={save.isPending}
        getOptionLabel={user => user.name && user.name !== user.email ? `${user.name} (${user.email})` : user.email}
        isOptionEqualToValue={(option, value) => option.id === value.id}
        onChange={(_, next) => setDraft(next)}
        renderInput={params => <TextField {...params} label="CIXCI admins" placeholder={selected.length ? '' : 'All CIXCI admins'} />} />
      {save.error && <Alert severity="error">{errorText(save.error)}</Alert>}
      <Box>
        <Button variant="contained" size="small" disabled={draft === null || save.isPending} onClick={() => draft && save.mutate(draft)}>Save recipients</Button>
        {draft !== null && <Button size="small" color="inherit" sx={{ ml: 1 }} disabled={save.isPending} onClick={() => setDraft(null)}>Cancel</Button>}
      </Box>
    </Stack>}
  </Paper>
}
