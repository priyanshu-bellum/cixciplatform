import { Fragment, useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogContent, DialogTitle, IconButton, MenuItem, Paper, Stack,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import SyncIcon from '@mui/icons-material/Sync'
import api from '../../lib/apiClient'
import { formatETDate } from '../../lib/formatters'
import { errorText } from '../../lib/apiErrors'

const BASE = '/integration/operations/vendor-requests/'
type Direction = '' | 'outbound' | 'inbound'
interface VendorSummary {
  vendor_company: string | null; vendor_name: string; total: number; errors: number; outbound: number; inbound: number; last_at: string
  last_error: { created_at: string; kind: string; status_code: number | null; error_code: string; error_message: string } | null
}
interface Summary { retention_days: number; total: number; errors: number; vendors: VendorSummary[] }
interface LogRow {
  id: string; created_at: string; direction: 'outbound' | 'inbound'; kind: string; vendor_company: string | null; vendor_name: string
  method: string; url: string; query: string; status_code: number | null; duration_ms: number; request_body: string; response_body: string
  error_code: string; error_message: string; provider_request_id: string; event_type: string; dispatch_id: string | null
  order_id: string | null; buyer_order_number: string; po_number: string
}
interface Page { results: LogRow[]; next: string | null }
interface Trace {
  order: { id: string; buyer: string; buyer_order_number: string; status: string; created_at: string; shipping: Record<string, string>
    lines: { sku: string; product_name: string; quantity: number; vendor: string }[] }
  buyer_requests: { created_at: string; key_label: string; status_code: number; duration_ms: number; error_message: string; user_agent: string }[]
  suborders: { suborder_id: string; vendor: string; status: string; dispatch: null | { po_number: string; mode: string; status: string
    error_code: string; attempts: number; external_order_id: string; summary: Record<string, unknown> } }[]
  vendor_requests: LogRow[]
}

const PERIODS = [{ value: 24, label: 'Last 24 hours' }, { value: 168, label: 'Last 7 days' }, { value: 720, label: 'Last 30 days' }, { value: 2160, label: 'Last 90 days' }]
const KINDS: Record<string, string> = {
  order_dispatch: 'Order sent', order_not_sent: 'Order not sent', order_cancel: 'Order cancel', shipment_poll: 'Shipment poll', finance_sync: 'Finance sync',
  catalog_sync: 'Catalog sync', catalog_test: 'Catalog test', catalog_lookup: 'Catalog lookup', webhook_register: 'Webhook register',
  webhook_rotate: 'Webhook secret rotate', webhook_test: 'Webhook test', webhook: 'Webhook received',
}
const failed = (row: { status_code: number | null; error_code: string }) => !row.status_code || row.status_code >= 400 || !!row.error_code
const pretty = (text: string) => { if (!text) return ''; try { return JSON.stringify(JSON.parse(text), null, 2) } catch { return text } }
const resultChip = (row: { status_code: number | null; error_code: string }) => <Chip size="small" color={failed(row) ? (row.status_code && row.status_code < 500 ? 'warning' : 'error') : 'success'}
  label={row.status_code ?? 'no answer'} />

function Body({ title, text }: { title: string; text: string }) {
  if (!text) return null
  return <Box sx={{ flex: '1 1 320px', minWidth: 0 }}>
    <Typography variant="caption" sx={{ fontWeight: 700 }}>{title}</Typography>
    <Box component="pre" sx={{ m: 0, mt: .5, p: 1, borderRadius: 1, bgcolor: 'action.hover', fontSize: 11, maxHeight: 280, overflow: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{pretty(text)}</Box>
  </Box>
}

function OrderTrace({ term, onClose }: { term: string; onClose: () => void }) {
  const trace = useQuery({ queryKey: ['vendor-order-trace', term], queryFn: async () => (await api.get<Trace>(BASE + 'order-trace/', { params: { order: term } })).data,
    enabled: !!term, retry: false, meta: { silent: true } })
  const data = trace.data
  return <Dialog open={!!term} onClose={onClose} maxWidth="lg" fullWidth>
    <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
      <Box sx={{ flex: 1 }}>Order trace</Box><IconButton onClick={onClose} aria-label="Close"><CloseIcon /></IconButton>
    </DialogTitle>
    <DialogContent dividers data-testid="order-trace">
      {trace.isLoading && <Box sx={{ textAlign: 'center', py: 4 }}><CircularProgress size={26} /></Box>}
      {trace.error && <Alert severity="warning">{errorText(trace.error)}</Alert>}
      {data && <Stack spacing={2}>
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography sx={{ fontWeight: 700 }}>1. Buyer order: {data.order.buyer} · {data.order.buyer_order_number || data.order.id}</Typography>
          <Typography variant="body2" color="text.secondary">Received {formatETDate(data.order.created_at)} · status {data.order.status} · ships to {[data.order.shipping.city, data.order.shipping.state, data.order.shipping.zip_code || data.order.shipping.zip].filter(Boolean).join(', ') || '—'}</Typography>
          <Box component="ul" sx={{ my: 1, pl: 3 }}>{data.order.lines.map((line, index) => <li key={index}><Typography variant="body2">{line.quantity} × {line.sku} {line.product_name ? `· ${line.product_name}` : ''} {line.vendor ? `(${line.vendor})` : ''}</Typography></li>)}</Box>
          {data.buyer_requests.length > 0
            ? data.buyer_requests.map((row, index) => <Typography key={index} variant="caption" sx={{ display: 'block' }}>Buyer API call {formatETDate(row.created_at)} · {row.key_label} · HTTP {row.status_code} · {row.duration_ms} ms {row.error_message ? `· ${row.error_message.slice(0, 160)}` : ''}</Typography>)
            : <Typography variant="caption" color="text.secondary">No API-key call recorded for this order (placed from the portal, or before API Activity started).</Typography>}
        </Paper>
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography sx={{ fontWeight: 700, mb: 1 }}>2. Vendor dispatch</Typography>
          {data.suborders.map(sub => <Box key={sub.suborder_id} sx={{ mb: 1 }}>
            <Typography variant="body2"><b>{sub.vendor}</b> · suborder {sub.status}</Typography>
            {sub.dispatch
              ? <Typography variant="caption" sx={{ display: 'block' }}>PO {sub.dispatch.po_number} · mode {sub.dispatch.mode} · <b>{sub.dispatch.status}</b>{sub.dispatch.error_code ? ` · ${sub.dispatch.error_code}` : ''} · attempts {sub.dispatch.attempts}{sub.dispatch.external_order_id ? ` · vendor order ${sub.dispatch.external_order_id}` : ''}</Typography>
              : <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>Not sent through a vendor API (CSV/email vendor, or not dispatched yet).</Typography>}
          </Box>)}
        </Paper>
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography sx={{ fontWeight: 700, mb: 1 }}>3. Requests with the vendor</Typography>
          {!data.vendor_requests.length && <Typography variant="body2" color="text.secondary">No vendor request recorded for this order yet.</Typography>}
          {data.vendor_requests.map(row => <Box key={row.id} sx={{ mb: 1.5 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: .5 }}>
              <Typography variant="body2" sx={{ minWidth: 150 }}>{formatETDate(row.created_at)}</Typography>
              <Chip size="small" variant="outlined" label={row.direction === 'outbound' ? 'CIXCI → vendor' : 'Vendor → CIXCI'} />
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{KINDS[row.kind] || row.kind}{row.event_type ? ` · ${row.event_type}` : ''}</Typography>
              {resultChip(row)}
              {row.error_code && <Typography variant="caption" color="error">{row.error_code}{row.error_message ? `: ${row.error_message}` : ''}</Typography>}
            </Stack>
            <Stack direction="row" sx={{ gap: 1.5, mt: .5, flexWrap: 'wrap' }}><Body title="Sent" text={row.request_body} /><Body title="Answer" text={row.response_body} /></Stack>
          </Box>)}
        </Paper>
      </Stack>}
    </DialogContent>
  </Dialog>
}

export default function VendorActivityPanel() {
  const [hours, setHours] = useState(168)
  const [direction, setDirection] = useState<Direction>('')
  const [errorsOnly, setErrorsOnly] = useState(false)
  const [vendor, setVendor] = useState<VendorSummary | null>(null)
  const [search, setSearch] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const [traceInput, setTraceInput] = useState('')
  const [trace, setTrace] = useState('')
  const params = { since_hours: hours, direction: direction || undefined, status: errorsOnly ? 'errors' : undefined,
    search: search.trim() || undefined, vendor: vendor?.vendor_company || undefined }
  const summary = useQuery({ queryKey: ['vendor-activity-summary', hours],
    queryFn: async () => (await api.get<Summary>(BASE + 'summary/', { params: { since_hours: hours } })).data })
  const requests = useInfiniteQuery({
    queryKey: ['vendor-activity', params], initialPageParam: '',
    queryFn: async ({ pageParam }) => (await api.get<Page>(BASE, { params: { ...params, page_size: 50, cursor: pageParam || undefined } })).data,
    getNextPageParam: last => last.next ? new URL(last.next).searchParams.get('cursor') : undefined,
  })
  const rows = requests.data?.pages.flatMap(page => page.results) || []
  const section = { p: 2, borderRadius: 2 }

  return <Stack spacing={2} data-testid="vendor-activity-panel">
    <Paper variant="outlined" sx={section}>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ alignItems: { md: 'center' }, mb: 1.5 }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>Vendor Activity</Typography>
          <Typography variant="body2" color="text.secondary">
            Every request CIXCI sends to a vendor API and every webhook a vendor sends, with the vendor's answer and errors.
            Customer names, streets, phones and emails are masked. Kept for {summary.data?.retention_days ?? 90} days.
          </Typography>
        </Box>
        <TextField select size="small" label="Period" value={hours} onChange={event => setHours(Number(event.target.value))} sx={{ minWidth: 160 }}>
          {PERIODS.map(period => <MenuItem key={period.value} value={period.value}>{period.label}</MenuItem>)}
        </TextField>
        <Button startIcon={<SyncIcon />} onClick={() => { void summary.refetch(); void requests.refetch() }}>Refresh</Button>
      </Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mb: 1.5 }}>
        <TextField size="small" fullWidth label="Trace an order" placeholder="Buyer order number, order id or supplier PO (CX-…)" value={traceInput}
          onChange={event => setTraceInput(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && traceInput.trim()) setTrace(traceInput.trim()) }} />
        <Button variant="contained" disabled={!traceInput.trim()} onClick={() => setTrace(traceInput.trim())}>Trace</Button>
      </Stack>
      {summary.error && <Alert severity="error">{errorText(summary.error)}</Alert>}
      {summary.data && <Stack direction="row" spacing={1} sx={{ mb: 1.5, flexWrap: 'wrap', rowGap: 1 }}>
        <Chip label={`${summary.data.total} requests`} />
        <Chip color={summary.data.errors ? 'error' : 'default'} variant={summary.data.errors ? 'filled' : 'outlined'} label={`${summary.data.errors} failed`} />
      </Stack>}
      <TableContainer><Table size="small" aria-label="Vendors">
        <TableHead><TableRow><TableCell>Vendor</TableCell><TableCell align="right">CIXCI → vendor</TableCell><TableCell align="right">Vendor → CIXCI</TableCell>
          <TableCell align="right">Failed</TableCell><TableCell>Last request</TableCell><TableCell>Last failure</TableCell></TableRow></TableHead>
        <TableBody>
          {(summary.data?.vendors || []).map(row => {
            const active = vendor?.vendor_company === row.vendor_company
            return <TableRow key={row.vendor_company || row.vendor_name} hover selected={active} sx={{ cursor: 'pointer' }} onClick={() => setVendor(active ? null : row)}>
              <TableCell sx={{ fontWeight: 600 }}>{row.vendor_name || '—'}</TableCell>
              <TableCell align="right">{row.outbound}</TableCell><TableCell align="right">{row.inbound}</TableCell>
              <TableCell align="right">{row.errors ? <Chip size="small" color="error" label={row.errors} /> : 0}</TableCell>
              <TableCell>{formatETDate(row.last_at)}</TableCell>
              <TableCell>{row.last_error ? <Typography variant="body2" color="error">{KINDS[row.last_error.kind] || row.last_error.kind} · {row.last_error.status_code ?? 'no answer'} {row.last_error.error_code} · {formatETDate(row.last_error.created_at)}</Typography> : '—'}</TableCell>
            </TableRow>
          })}
          {summary.data && !summary.data.vendors.length && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>No vendor traffic in this period.</TableCell></TableRow>}
        </TableBody>
      </Table></TableContainer>
    </Paper>

    <Paper variant="outlined" sx={section}>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1} sx={{ alignItems: { md: 'center' }, mb: 1.5 }}>
        <Typography sx={{ fontWeight: 700, flex: 1 }}>Requests{vendor ? ` · ${vendor.vendor_name}` : ''}</Typography>
        {vendor && <Chip size="small" label="All vendors" onDelete={() => setVendor(null)} />}
        <TextField select size="small" label="Direction" value={direction} onChange={event => setDirection(event.target.value as Direction)} sx={{ minWidth: 170 }}>
          <MenuItem value="">Both directions</MenuItem><MenuItem value="outbound">CIXCI → vendor</MenuItem><MenuItem value="inbound">Vendor → CIXCI</MenuItem>
        </TextField>
        <TextField size="small" label="PO, order number, request id or event" value={search} onChange={event => setSearch(event.target.value)} />
        <Chip clickable color={errorsOnly ? 'primary' : 'default'} variant={errorsOnly ? 'filled' : 'outlined'} label="Errors only" onClick={() => setErrorsOnly(!errorsOnly)} />
      </Stack>
      {requests.error && <Alert severity="error">{errorText(requests.error)}</Alert>}
      <TableContainer><Table size="small" stickyHeader aria-label="Vendor requests">
        <TableHead><TableRow><TableCell>Time (ET)</TableCell><TableCell>Vendor</TableCell><TableCell>What</TableCell><TableCell>Request</TableCell>
          <TableCell>Result</TableCell><TableCell align="right">Time taken</TableCell></TableRow></TableHead>
        <TableBody>
          {rows.map(row => <Fragment key={row.id}>
            <TableRow hover sx={{ cursor: 'pointer', '& > td': { borderBottom: open === row.id ? 'none' : undefined } }} onClick={() => setOpen(open === row.id ? null : row.id)}>
              <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatETDate(row.created_at)}</TableCell>
              <TableCell><Typography variant="body2" sx={{ fontWeight: 600 }}>{row.vendor_name || '—'}</Typography>
                <Typography variant="caption" color="text.secondary">{row.direction === 'outbound' ? 'CIXCI → vendor' : 'Vendor → CIXCI'}</Typography></TableCell>
              <TableCell><Typography variant="body2">{KINDS[row.kind] || row.kind}</Typography>
                <Typography variant="caption" color="text.secondary">{[row.event_type, row.po_number, row.buyer_order_number].filter(Boolean).join(' · ')}</Typography></TableCell>
              <TableCell sx={{ fontFamily: 'monospace', fontSize: 12, wordBreak: 'break-all' }}><b>{row.method}</b> {row.url.replace(/^https?:\/\//, '')}</TableCell>
              <TableCell>{resultChip(row)}{row.error_code && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{row.error_code}</Typography>}</TableCell>
              <TableCell align="right">{row.duration_ms} ms</TableCell>
            </TableRow>
            <TableRow><TableCell colSpan={6} sx={{ py: 0 }}>
              <Collapse in={open === row.id} unmountOnExit>
                <Stack spacing={1.5} sx={{ py: 1.5 }} data-testid="vendor-request-detail">
                  {row.error_message && <Alert severity={row.status_code && row.status_code < 500 ? 'warning' : 'error'}><b>Vendor said:</b> {row.error_message}</Alert>}
                  <Typography variant="body2">
                    {row.query && <>Query: <code>{row.query}</code> · </>}
                    {row.provider_request_id && <>Vendor request id: <code>{row.provider_request_id}</code> · </>}
                    {row.po_number && <>PO: <code>{row.po_number}</code> · </>}
                    {row.buyer_order_number && <>Buyer order: <code>{row.buyer_order_number}</code></>}
                  </Typography>
                  <Stack direction="row" sx={{ gap: 1.5, flexWrap: 'wrap' }}>
                    <Body title={row.direction === 'outbound' ? 'Sent to vendor' : 'Received from vendor'} text={row.request_body} />
                    <Body title={row.direction === 'outbound' ? 'Vendor answer' : 'CIXCI answer'} text={row.response_body} />
                  </Stack>
                  {!row.request_body && !row.response_body && <Typography variant="body2" color="text.secondary">Bodies are not kept for this kind of request (large catalog pages).</Typography>}
                  {(row.order_id || row.po_number || row.buyer_order_number) && <Box>
                    <Button size="small" variant="outlined" onClick={() => setTrace(row.order_id || row.po_number || row.buyer_order_number)}>Open order trace</Button></Box>}
                </Stack>
              </Collapse>
            </TableCell></TableRow>
          </Fragment>)}
          {requests.isLoading && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', py: 3 }}><CircularProgress size={24} /></TableCell></TableRow>}
          {!requests.isLoading && !rows.length && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>No requests match these filters.</TableCell></TableRow>}
        </TableBody>
      </Table></TableContainer>
      {requests.hasNextPage && <Box sx={{ textAlign: 'center', mt: 1.5 }}>
        <Button disabled={requests.isFetchingNextPage} onClick={() => void requests.fetchNextPage()}>Load older requests</Button></Box>}
    </Paper>
    <OrderTrace term={trace} onClose={() => setTrace('')} />
  </Stack>
}
