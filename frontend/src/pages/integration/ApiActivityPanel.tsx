import { Fragment, useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Alert, Box, Button, Chip, CircularProgress, Collapse, MenuItem, Paper, Stack,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography } from '@mui/material'
import SyncIcon from '@mui/icons-material/Sync'
import api from '../../lib/apiClient'
import { formatETDate } from '../../lib/formatters'
import { errorText } from '../../lib/apiErrors'

const BASE = '/integration/operations/api-requests/'
type StatusFilter = '' | 'errors' | '4xx' | '5xx' | 'success'
interface KeySummary {
  api_key: string | null; key_label: string; key_prefix: string; company_scope_reference: string | null; company_name: string
  total: number; errors: number; last_at: string; last_error: { created_at: string; status_code: number; path: string } | null
}
interface Summary { retention_days: number; total: number; errors: number; keys: KeySummary[] }
interface RequestRow {
  id: string; created_at: string; api_key: string | null; key_label: string; key_prefix: string; company_name: string
  storefront_reference: string; method: string; path: string; query_string: string; status_code: number; duration_ms: number
  ip_address: string | null; user_agent: string; error_message: string
}
interface Page { results: RequestRow[]; next: string | null }

const PERIODS = [{ value: 24, label: 'Last 24 hours' }, { value: 168, label: 'Last 7 days' }, { value: 720, label: 'Last 30 days' }, { value: 2160, label: 'Last 90 days' }]
const STATUS_LABEL: Record<Exclude<StatusFilter, ''>, string> = { errors: 'All errors', '4xx': 'Rejected (4xx)', '5xx': 'Server errors (5xx)', success: 'Successful' }
const statusColor = (code: number) => code >= 500 ? 'error' : code >= 400 ? 'warning' : 'success'
// Plain-language reason for the codes integrators hit most.
const STATUS_HINT: Record<number, string> = {
  400: 'The request was invalid', 401: 'Key missing, wrong or switched off', 403: 'Key is valid but not allowed to do this',
  404: 'Endpoint or record not found', 429: 'Too many requests (rate limit)', 500: 'Error on the CIXCI server',
}
const keyName = (row: { key_label: string; key_prefix: string; api_key: string | null }) =>
  row.api_key ? row.key_label || row.key_prefix + '…' : `Unknown key ${row.key_prefix}…`
const readable = (text: string) => {
  try {
    // The platform error envelope can nest the reason: { detail: { detail: "..." } }.
    let detail = JSON.parse(text) as unknown
    while (detail && typeof detail === 'object' && 'detail' in detail) detail = (detail as { detail: unknown }).detail
    return typeof detail === 'string' ? detail : JSON.stringify(detail, null, 2)
  } catch { return text }
}

export default function ApiActivityPanel() {
  const [hours, setHours] = useState(168)
  const [status, setStatus] = useState<StatusFilter>('')
  const [selected, setSelected] = useState<KeySummary | null>(null)
  const [search, setSearch] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const params = {
    since_hours: hours, status: status || undefined, search: search.trim() || undefined,
    // An unknown key has no id; it is narrowed by its visible prefix instead.
    api_key: selected?.api_key || undefined,
    unknown_key: selected && !selected.api_key ? 'true' : undefined,
    key_prefix: selected && !selected.api_key ? selected.key_prefix : undefined,
  }
  const summary = useQuery({ queryKey: ['api-activity-summary', hours, search],
    queryFn: async () => (await api.get<Summary>(BASE + 'summary/', { params: { since_hours: hours, search: search.trim() || undefined } })).data })
  const requests = useInfiniteQuery({
    queryKey: ['api-activity', params],
    initialPageParam: '',
    queryFn: async ({ pageParam }) => (await api.get<Page>(BASE, { params: { ...params, page_size: 50, cursor: pageParam || undefined } })).data,
    getNextPageParam: last => last.next ? new URL(last.next).searchParams.get('cursor') : undefined,
  })
  const rows = requests.data?.pages.flatMap(page => page.results) || []
  const refresh = () => { void summary.refetch(); void requests.refetch() }
  const section = { p: 2, borderRadius: 2 }

  return <Stack spacing={2} data-testid="api-activity-panel">
    <Paper variant="outlined" sx={section}>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ alignItems: { md: 'center' }, mb: 1.5 }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>API Activity</Typography>
          <Typography variant="body2" color="text.secondary">
            Every request made with a company API key, including rejected keys. Kept for {summary.data?.retention_days ?? 90} days.
          </Typography>
        </Box>
        <TextField select size="small" label="Period" value={hours} onChange={event => setHours(Number(event.target.value))} sx={{ minWidth: 160 }}>
          {PERIODS.map(period => <MenuItem key={period.value} value={period.value}>{period.label}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Endpoint contains" value={search} onChange={event => setSearch(event.target.value)} placeholder="/catalog/products" />
        <Button startIcon={<SyncIcon />} onClick={refresh}>Refresh</Button>
      </Stack>
      {summary.error && <Alert severity="error">{errorText(summary.error)}</Alert>}
      {summary.data && <Stack direction="row" spacing={1} sx={{ mb: 1.5, flexWrap: 'wrap', rowGap: 1 }}>
        <Chip label={`${summary.data.total} requests`} />
        <Chip color={summary.data.errors ? 'error' : 'default'} variant={summary.data.errors ? 'filled' : 'outlined'} label={`${summary.data.errors} failed`} />
        <Chip variant="outlined" label={`${summary.data.keys.length} keys used`} />
      </Stack>}
      <TableContainer><Table size="small" aria-label="Keys used">
        <TableHead><TableRow><TableCell>Company</TableCell><TableCell>Key</TableCell><TableCell align="right">Requests</TableCell>
          <TableCell align="right">Failed</TableCell><TableCell>Last request</TableCell><TableCell>Last failure</TableCell></TableRow></TableHead>
        <TableBody>
          {(summary.data?.keys || []).map(row => {
            const active = selected?.key_prefix === row.key_prefix && selected?.api_key === row.api_key
            return <TableRow key={(row.api_key || '') + row.key_prefix} hover selected={active} sx={{ cursor: 'pointer' }}
              onClick={() => setSelected(active ? null : row)}>
              <TableCell sx={{ fontWeight: 600 }}>{row.company_name || '—'}</TableCell>
              <TableCell>{keyName(row)}</TableCell>
              <TableCell align="right">{row.total}</TableCell>
              <TableCell align="right">{row.errors ? <Chip size="small" color="error" label={row.errors} /> : 0}</TableCell>
              <TableCell>{formatETDate(row.last_at)}</TableCell>
              <TableCell>{row.last_error
                ? <Typography variant="body2" color="error">{row.last_error.status_code} · {row.last_error.path} · {formatETDate(row.last_error.created_at)}</Typography>
                : '—'}</TableCell>
            </TableRow>
          })}
          {summary.data && !summary.data.keys.length && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>
            No API key was used in this period.</TableCell></TableRow>}
        </TableBody>
      </Table></TableContainer>
    </Paper>

    <Paper variant="outlined" sx={section}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1.5, flexWrap: 'wrap', rowGap: 1 }}>
        <Typography sx={{ fontWeight: 700, flex: 1 }}>Requests{selected ? ` · ${selected.company_name || 'Unknown company'} · ${keyName(selected)}` : ''}</Typography>
        {selected && <Chip size="small" label="Show all keys" onDelete={() => setSelected(null)} />}
        {(Object.keys(STATUS_LABEL) as Exclude<StatusFilter, ''>[]).map(value =>
          <Chip key={value} size="small" clickable color={status === value ? 'primary' : 'default'} variant={status === value ? 'filled' : 'outlined'}
            label={STATUS_LABEL[value]} onClick={() => setStatus(status === value ? '' : value)} />)}
      </Stack>
      {requests.error && <Alert severity="error">{errorText(requests.error)}</Alert>}
      <TableContainer sx={{ maxHeight: 560 }}><Table size="small" stickyHeader aria-label="API requests">
        <TableHead><TableRow><TableCell>Time (ET)</TableCell><TableCell>Company / key</TableCell><TableCell>Request</TableCell>
          <TableCell>Result</TableCell><TableCell align="right">Time taken</TableCell><TableCell>Caller</TableCell></TableRow></TableHead>
        <TableBody>
          {rows.map(row => <Fragment key={row.id}>
            <TableRow hover sx={{ cursor: 'pointer', '& > td': { borderBottom: open === row.id ? 'none' : undefined } }} onClick={() => setOpen(open === row.id ? null : row.id)}>
              <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatETDate(row.created_at)}</TableCell>
              <TableCell><Typography variant="body2" sx={{ fontWeight: 600 }}>{row.company_name || '—'}</Typography>
                <Typography variant="caption" color="text.secondary">{keyName(row)}</Typography></TableCell>
              <TableCell sx={{ fontFamily: 'monospace', fontSize: 12, wordBreak: 'break-all' }}><b>{row.method}</b> {row.path}</TableCell>
              <TableCell><Chip size="small" color={statusColor(row.status_code)} label={row.status_code} />
                {row.status_code >= 400 && <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{STATUS_HINT[row.status_code] || 'Request failed'}</Typography>}</TableCell>
              <TableCell align="right">{row.duration_ms} ms</TableCell>
              <TableCell><Typography variant="body2">{row.ip_address || '—'}</Typography>
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{row.user_agent}</Typography></TableCell>
            </TableRow>
            <TableRow><TableCell colSpan={6} sx={{ py: 0 }}>
              <Collapse in={open === row.id} unmountOnExit>
                <Stack spacing={1} sx={{ py: 1.5 }} data-testid="api-request-detail">
                  <Typography variant="body2"><b>Full request:</b> <Box component="code" sx={{ wordBreak: 'break-all' }}>{row.method} {row.path}{row.query_string ? '?' + row.query_string : ''}</Box></Typography>
                  {row.storefront_reference && <Typography variant="body2"><b>Storefront:</b> {row.storefront_reference}</Typography>}
                  <Typography variant="body2"><b>User agent:</b> {row.user_agent || '—'}</Typography>
                  {row.error_message
                    ? <Alert severity={row.status_code >= 500 ? 'error' : 'warning'}><b>What CIXCI answered:</b>
                        <Box component="pre" sx={{ m: 0, mt: .5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 12 }}>{readable(row.error_message)}</Box></Alert>
                    : row.status_code < 400 && <Typography variant="body2" color="text.secondary">Succeeded. Response data is not stored.</Typography>}
                </Stack>
              </Collapse>
            </TableCell></TableRow>
          </Fragment>)}
          {requests.isLoading && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', py: 3 }}><CircularProgress size={24} /></TableCell></TableRow>}
          {!requests.isLoading && !rows.length && <TableRow><TableCell colSpan={6} sx={{ textAlign: 'center', color: 'text.secondary', py: 3 }}>
            No requests match these filters.</TableCell></TableRow>}
        </TableBody>
      </Table></TableContainer>
      {requests.hasNextPage && <Box sx={{ textAlign: 'center', mt: 1.5 }}>
        <Button disabled={requests.isFetchingNextPage} onClick={() => void requests.fetchNextPage()}>Load older requests</Button></Box>}
    </Paper>
  </Stack>
}
