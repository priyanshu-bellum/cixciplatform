import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, Table,
  TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material'
import CompareArrowsIcon from '@mui/icons-material/CompareArrows'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { formatETDate } from '../../lib/formatters'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'

// Vendor evidence: a vendor's own invoices and credit memos compared with the CIXCI statement.
// A vendor uploads CSV files and reads the result; a CIXCI admin resolves the differences.

type Kind = 'invoices' | 'credit_memos'
type CheckError = { document_number: string; line_id: string; field: string; message: string; row?: number }
type Batch = {
  id: string; kind: Kind; source: string; submission_reference: string; status: string; statement_id: string | null
  document_count: number; line_count: number; received_at: string; errors: CheckError[]
}
type Difference = {
  id: string; kind: string; status: string; resolution: string; statement_number: number | null; document_number: string
  line_id: string; order_reference: string; sku: string; vendor_value: string; cixci_value: string; detail: string
  resolution_note: string; created_at: string; vendor_name?: string
}
type Summary = {
  lines_compared: number; matched: number; mismatched: number; missing_in_cixci: number; missing_in_vendor_file: number
  duplicate: number; review_required: number; open_exceptions: number
}
type Statement = { id: string; invoice_number: number | null; period_start: string; period_end: string }

const KIND_LABELS: Record<string, string> = {
  quantity_mismatch: 'Quantity differs', price_mismatch: 'Unit price differs', amount_mismatch: 'Amount differs',
  currency_mismatch: 'Currency differs', missing_in_cixci: 'Not on a CIXCI statement', missing_in_vendor_file: 'Not invoiced by the vendor',
  duplicate: 'Invoiced twice', credit_mismatch: 'Credit differs', review_required: 'Needs review',
}
const STATUS_LABELS: Record<string, string> = {
  received: 'Received', validating: 'Checking', validation_failed: 'Check failed', matching: 'Comparing', complete: 'Compared',
}
const TEMPLATES: Record<Kind, string> = {
  invoices: 'submission_reference,invoice_number,invoice_date,currency,line_id,buyer_order_number,sku,quantity,unit_price,amount\n'
    + 'BATCH-2026-11-A,INV-88231,2026-11-21,USD,INV-88231-1,MVNO-ORD-2026-90412,CASE-IP16-CLR,2,5.00,10.00\n',
  credit_memos: 'submission_reference,credit_memo_number,credit_date,currency,line_id,original_invoice_number,buyer_order_number,sku,quantity,amount,return_number,reason\n'
    + 'CM-BATCH-2026-12-A,CM-1045,2026-12-02,USD,CM-1045-1,INV-88231,MVNO-ORD-2026-90412,CASE-IP16-CLR,1,5.00,RAN-20261120-01,Customer return\n',
}
const rowsOf = <T,>(data: unknown): T[] => {
  const rows = (data as { results?: T[] } | null)?.results
  return rows ?? (Array.isArray(data) ? data as T[] : [])
}
// Amounts and unit prices are whole cents; a quantity or a currency is shown as sent.
const shown = (kind: string, value: string) => {
  if (!value || !/(price|amount|credit|duplicate|missing)/.test(kind)) return value || '-'
  const [cents, currency] = value.split(' ')
  return Number.isFinite(Number(cents)) ? `$${(Number(cents) / 100).toFixed(2)}${currency ? ` ${currency}` : ''}` : value
}

function downloadTemplate(kind: Kind) {
  const url = URL.createObjectURL(new Blob([TEMPLATES[kind]], { type: 'text/csv' }))
  const link = document.createElement('a')
  link.href = url
  link.download = kind === 'invoices' ? 'vendor_invoices_template.csv' : 'vendor_credit_memos_template.csv'
  link.click()
  URL.revokeObjectURL(url)
}

function DifferenceTable({ rows, admin, onResolve }: { rows: Difference[]; admin?: boolean; onResolve?: (row: Difference) => void }) {
  return <TableContainer>
    <Table size="small">
      <TableHead>
        <TableRow>
          {admin && <TableCell>Vendor</TableCell>}
          <TableCell>Difference</TableCell><TableCell>Statement</TableCell><TableCell>Vendor document</TableCell>
          <TableCell>Order</TableCell><TableCell>SKU</TableCell><TableCell>Vendor</TableCell><TableCell>CIXCI</TableCell>
          <TableCell>Status</TableCell>{admin && <TableCell />}
        </TableRow>
      </TableHead>
      <TableBody>
        {rows.map(row => <TableRow key={row.id}>
          {admin && <TableCell>{row.vendor_name || '-'}</TableCell>}
          <TableCell>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>{KIND_LABELS[row.kind] || row.kind.replace(/_/g, ' ')}</Typography>
            {row.detail && <Typography variant="caption" color="text.secondary">{row.detail}</Typography>}
          </TableCell>
          <TableCell>{row.statement_number ?? '-'}</TableCell>
          <TableCell>{row.document_number || '-'}</TableCell>
          <TableCell sx={{ wordBreak: 'break-all', maxWidth: 220 }}>{row.order_reference || '-'}</TableCell>
          <TableCell>{row.sku || '-'}</TableCell>
          <TableCell>{shown(row.kind, row.vendor_value)}</TableCell>
          <TableCell>{shown(row.kind, row.cixci_value)}</TableCell>
          <TableCell>
            <Chip size="small" color={row.status === 'open' ? 'warning' : 'default'}
              label={row.status === 'open' ? 'Open' : row.resolution === 'admin' ? 'Resolved' : row.resolution === 'superseded' ? 'Corrected by vendor' : 'Invoiced later'} />
            {row.resolution_note && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{row.resolution_note}</Typography>}
          </TableCell>
          {admin && <TableCell align="right">
            {row.status === 'open' && <Button size="small" onClick={() => onResolve?.(row)}>Resolve</Button>}
          </TableCell>}
        </TableRow>)}
      </TableBody>
    </Table>
  </TableContainer>
}

function BatchResult({ batch }: { batch: Batch }) {
  const done = batch.status === 'complete'
  const summary = useQuery({
    queryKey: ['vendor-evidence-summary', batch.id], enabled: done,
    queryFn: async () => (await api.get<Summary>(`/vendor-finance/reconciliations/${batch.id}/`)).data,
  })
  const differences = useQuery({
    queryKey: ['vendor-evidence-differences', batch.id], enabled: done,
    queryFn: async () => rowsOf<Difference>((await api.get(`/vendor-finance/reconciliations/${batch.id}/exceptions/`)).data),
  })
  if (batch.status === 'validation_failed') return <Box sx={{ p: 2 }}>
    <Alert severity="error" sx={{ mb: 1 }}>
      Nothing from this file was stored. Correct the rows below and upload the file again under a new submission reference.
    </Alert>
    <Table size="small">
      <TableHead><TableRow><TableCell>Row</TableCell><TableCell>Document</TableCell><TableCell>Line</TableCell><TableCell>Column</TableCell><TableCell>Problem</TableCell></TableRow></TableHead>
      <TableBody>
        {batch.errors.map((item, index) => <TableRow key={index}>
          <TableCell>{item.row ?? '-'}</TableCell><TableCell>{item.document_number || '-'}</TableCell>
          <TableCell>{item.line_id || '-'}</TableCell><TableCell>{item.field}</TableCell><TableCell>{item.message}</TableCell>
        </TableRow>)}
      </TableBody>
    </Table>
  </Box>
  if (!done) return <Box sx={{ p: 2 }}><Typography variant="body2" color="text.secondary">The file is still being checked. Refresh in a moment.</Typography></Box>
  if (summary.isLoading || differences.isLoading) return <Box sx={{ p: 2 }}><CircularProgress size={20} /></Box>
  if (summary.error || differences.error) return <Alert severity="error" sx={{ m: 2 }}>{errorText(summary.error || differences.error)}</Alert>
  const totals = summary.data!
  return <Box sx={{ p: 2 }}>
    <Stack direction="row" spacing={1} sx={{ mb: 1.5, flexWrap: 'wrap', rowGap: 1 }}>
      <Chip size="small" label={`${totals.lines_compared} lines compared`} />
      <Chip size="small" color="success" label={`${totals.matched} matched`} />
      <Chip size="small" color={totals.open_exceptions ? 'warning' : 'default'} label={`${totals.open_exceptions} open differences`} />
    </Stack>
    {differences.data!.length ? <DifferenceTable rows={differences.data!} />
      : <Typography variant="body2" color="text.secondary">Every line matches the CIXCI statement.</Typography>}
  </Box>
}

function VendorView() {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [kind, setKind] = useState<Kind>('invoices')
  const [statementId, setStatementId] = useState('')
  const [openId, setOpenId] = useState<string | null>(null)
  const [refused, setRefused] = useState('')
  const picker = useRef<HTMLInputElement>(null)

  const batches = useQuery({
    queryKey: ['vendor-evidence-batches'],
    queryFn: async () => rowsOf<Batch>((await api.get('/vendor-finance/reconciliation-submissions/')).data),
  })
  const statements = useQuery({
    queryKey: ['vendor-evidence-statements'],
    queryFn: async () => rowsOf<Statement>((await api.get('/vendor-finance/statements/')).data),
  })
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append('file', file)
      if (kind === 'invoices' && statementId) form.append('statement_id', statementId)
      const url = kind === 'invoices' ? '/vendor-finance/reconciliation-submissions/csv/' : '/vendor-finance/credit-memos/csv/'
      return (await api.post<Batch>(url, form, { headers: { 'Content-Type': 'multipart/form-data' } })).data
    },
    onSuccess: batch => {
      setRefused('')
      setOpenId(batch.id)
      client.invalidateQueries({ queryKey: ['vendor-evidence-batches'] })
      showSnackbar('File received. Its result is shown below.', 'success')
    },
    onError: error => setRefused(errorText(error, 'The file could not be uploaded.')),
    meta: { silent: true },
  })

  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">
      Upload your own invoices or credit memos as a CSV file. Each line is compared with the CIXCI statement line of the same
      order and SKU. Your file never changes a CIXCI statement; differences are listed here and resolved by CIXCI.
    </Typography>
    <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ alignItems: { md: 'center' } }}>
      <ToggleButtonGroup size="small" exclusive value={kind} onChange={(_, value) => value && setKind(value)}>
        <ToggleButton value="invoices">Invoices</ToggleButton>
        <ToggleButton value="credit_memos">Credit memos</ToggleButton>
      </ToggleButtonGroup>
      {kind === 'invoices' && <TextField select size="small" label="Statement (optional)" value={statementId}
        onChange={event => setStatementId(event.target.value)} sx={{ minWidth: 260 }}
        helperText="With a statement chosen, its lines you did not invoice are listed too.">
        <MenuItem value="">No statement</MenuItem>
        {(statements.data || []).map(item => <MenuItem key={item.id} value={item.id}>
          {item.invoice_number ?? 'Statement'} ({item.period_start} to {item.period_end})
        </MenuItem>)}
      </TextField>}
      <input ref={picker} type="file" accept=".csv,text/csv" hidden onChange={event => {
        const file = event.target.files?.[0]
        event.target.value = ''
        if (file) upload.mutate(file)
      }} />
      <Button variant="contained" size="small" disabled={upload.isPending} onClick={() => picker.current?.click()}
        startIcon={upload.isPending ? <CircularProgress size={16} /> : <UploadFileIcon />}>
        Upload CSV
      </Button>
      <Button size="small" onClick={() => downloadTemplate(kind)}>Download template</Button>
    </Stack>
    {refused && <Alert severity="error" onClose={() => setRefused('')}>{refused}</Alert>}
    {batches.error ? <Alert severity="error">{errorText(batches.error)}</Alert>
      : batches.isLoading ? <CircularProgress size={22} />
      : !batches.data!.length ? <Typography variant="body2" color="text.secondary">No files sent yet.</Typography>
      : <TableContainer component={Paper} variant="outlined">
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>Reference</TableCell><TableCell>Type</TableCell><TableCell>Sent by</TableCell><TableCell>Lines</TableCell>
            <TableCell>Received</TableCell><TableCell>Status</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {batches.data!.flatMap(batch => [
              <TableRow key={batch.id} hover>
                <TableCell>{batch.submission_reference}</TableCell>
                <TableCell>{batch.kind === 'invoices' ? 'Invoices' : 'Credit memos'}</TableCell>
                <TableCell>{batch.source === 'csv' ? 'CSV file' : 'API'}</TableCell>
                <TableCell>{batch.line_count}</TableCell>
                <TableCell>{formatETDate(batch.received_at)}</TableCell>
                <TableCell><Chip size="small" color={batch.status === 'validation_failed' ? 'error' : batch.status === 'complete' ? 'success' : 'default'}
                  label={STATUS_LABELS[batch.status] || batch.status} /></TableCell>
                <TableCell align="right">
                  <Button size="small" onClick={() => setOpenId(openId === batch.id ? null : batch.id)}>{openId === batch.id ? 'Hide' : 'Result'}</Button>
                </TableCell>
              </TableRow>,
              openId === batch.id && <TableRow key={`${batch.id}-result`}>
                <TableCell colSpan={7} sx={{ p: 0, bgcolor: 'action.hover' }}><BatchResult batch={batch} /></TableCell>
              </TableRow>,
            ])}
          </TableBody>
        </Table>
      </TableContainer>}
  </Stack>
}

function AdminView() {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [status, setStatus] = useState<'open' | 'resolved'>('open')
  const [resolving, setResolving] = useState<Difference | null>(null)
  const [note, setNote] = useState('')
  const differences = useQuery({
    queryKey: ['reconciliation-differences', status],
    queryFn: async () => rowsOf<Difference>((await api.get('/invoicing/reconciliation-exceptions/', { params: { status } })).data),
  })
  const resolve = useMutation({
    mutationFn: async () => (await api.post(`/invoicing/reconciliation-exceptions/${resolving!.id}/resolve/`, { note: note.trim() })).data,
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['reconciliation-differences'] })
      setResolving(null); setNote('')
      showSnackbar('Difference resolved.', 'success')
    },
    meta: { silent: true },
  })
  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">
      Differences between a vendor's own invoices or credit memos and the CIXCI statement. While a statement has an open
      difference it cannot be marked acknowledged, partially paid or paid. Resolving a difference changes no statement.
    </Typography>
    <ToggleButtonGroup size="small" exclusive value={status} onChange={(_, value) => value && setStatus(value)}>
      <ToggleButton value="open">Open</ToggleButton>
      <ToggleButton value="resolved">Resolved</ToggleButton>
    </ToggleButtonGroup>
    {differences.error ? <Alert severity="error">{errorText(differences.error)}</Alert>
      : differences.isLoading ? <CircularProgress size={22} />
      : !differences.data!.length ? <Typography variant="body2" color="text.secondary">No {status} differences.</Typography>
      : <Paper variant="outlined"><DifferenceTable rows={differences.data!} admin onResolve={row => { setResolving(row); setNote('') }} /></Paper>}
    <Dialog open={!!resolving} onClose={() => !resolve.isPending && setResolving(null)} maxWidth="sm" fullWidth>
      <DialogTitle>Resolve difference</DialogTitle>
      <DialogContent>
        {resolving && <Typography variant="body2" sx={{ mb: 2 }}>
          {KIND_LABELS[resolving.kind] || resolving.kind}: {resolving.vendor_name || 'vendor'}, SKU {resolving.sku || '-'}, vendor{' '}
          {shown(resolving.kind, resolving.vendor_value)}, CIXCI {shown(resolving.kind, resolving.cixci_value)}.
        </Typography>}
        <TextField label="How was it resolved?" value={note} onChange={event => setNote(event.target.value)} multiline minRows={2} fullWidth
          required autoFocus />
        {resolve.error && <Alert severity="error" sx={{ mt: 2 }}>{errorText(resolve.error)}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={() => setResolving(null)} disabled={resolve.isPending}>Cancel</Button>
        <Button variant="contained" disabled={!note.trim() || resolve.isPending} onClick={() => resolve.mutate()}>Resolve</Button>
      </DialogActions>
    </Dialog>
  </Stack>
}

export default function VendorEvidencePanel({ admin }: { admin: boolean }) {
  return <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2, mt: 3 }} data-testid="vendor-evidence-panel">
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
      <CompareArrowsIcon color="action" />
      <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>
        {admin ? 'Vendor Invoice Differences' : 'Your Invoices and Credit Memos'}
      </Typography>
    </Stack>
    {admin ? <AdminView /> : <VendorView />}
  </Paper>
}
