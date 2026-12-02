import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Avatar, Box, Button, Chip, CircularProgress, Drawer, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import ErrorIcon from '@mui/icons-material/Error'
import HourglassIcon from '@mui/icons-material/HourglassTop'
import InfoIcon from '@mui/icons-material/InfoOutlined'
import RefreshIcon from '@mui/icons-material/Refresh'
import InventoryIcon from '@mui/icons-material/Inventory2Outlined'
import api from '../../lib/apiClient'
import { getImageUrl } from '../../lib/formatters'
import { COMPATIBILITY_LABELS, apiError } from '../../hooks/useCompatibilityOptions'
import CompatibilityFields from '../../components/CompatibilityFields'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import { describeIssue, importStepLabels, issueStep } from './vendorAuditData'
import type { ImportCheck, ImportStep, ImportStepKey, UnimportedRow } from './vendorAuditData'

const base = '/catalog/products/'
const panel = { p: 2, minWidth: 0, bgcolor: 'var(--bg-surface, var(--mui-palette-background-paper))', borderColor: 'var(--border, var(--mui-palette-divider))' }
const mutedTileBg = 'var(--bg-elevated, rgba(127,127,127,.08))'
// Same desktop workspace as the product audit: two panes filling the screen, each scrolling on its own.
const paneSx = { display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden' } as const
const scrollSx = { overflowY: 'auto', minHeight: 0, flex: 1, scrollbarWidth: 'thin', scrollbarGutter: 'stable' } as const
type Corrections = Partial<Record<'product_category' | 'launch_date' | 'msrp' | 'vendor_wholesale_price_amount' | 'map_price', string>>
const imageUrl = (value?: string) => {
  if (!value) return ''
  try { const url = new URL(getImageUrl(value)); return ['http:', 'https:'].includes(url.protocol) ? url.href : '' } catch { return '' }
}
const firstStep = (row: UnimportedRow): ImportStepKey => {
  const steps = row.review_errors.map(issueStep).filter(step => step !== 'images')
  return steps[0] || 'other'
}

export default function VendorAuditUnimported({ vendor }: { vendor: string }) {
  const [search, setSearch] = useState('')
  const [reason, setReason] = useState<ImportStepKey | 'all'>('all')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const rows = useQuery({ queryKey: ['vendor-audit-unimported', vendor], queryFn: async () =>
    (await api.get<{ count: number; results: UnimportedRow[] }>(base + 'vendor-audit-unimported/', { params: { vendor } })).data })
  const all = useMemo(() => rows.data?.results || [], [rows.data])
  const counts = useMemo(() => all.reduce<Partial<Record<ImportStepKey, number>>>((result, row) => {
    const key = firstStep(row); result[key] = (result[key] || 0) + 1; return result
  }, {}), [all])
  const text = search.trim().toLowerCase()
  const list = all.filter(row => (reason === 'all' || firstStep(row) === reason)
    && (!text || `${row.name} ${row.sku} ${row.vendor_category} ${row.brand}`.toLowerCase().includes(text)))
  const selected = all.find(row => row.id === selectedId)

  return <Box data-testid="audit-unimported" sx={{ display: 'grid', gridTemplateColumns: { xs: 'minmax(0,1fr)', lg: '360px minmax(0,1fr)' },
    height: { lg: 'calc(100vh - 88px)' }, minHeight: { lg: 520 }, gap: 2, mb: 2 }}>
    <Paper variant="outlined" sx={{ ...panel, ...paneSx, p: 1.5, maxHeight: { xs: 520, lg: 'none' } }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
        <Typography sx={{ fontWeight: 700, fontSize: 14, flex: 1 }}>Not imported ({rows.data?.count ?? '…'})</Typography>
        {rows.isFetching && <CircularProgress size={16} />}
        <Button size="small" startIcon={<RefreshIcon sx={{ fontSize: 16 }} />} onClick={() => void rows.refetch()}>Refresh</Button>
      </Stack>
      <Typography variant="caption" color="text.secondary" sx={{ mb: 1 }}>
        In the vendor's API feed but not in CIXCI. Open one to see which import rule stops it and how to import it.
      </Typography>
      <TextField size="small" placeholder="Search name, SKU, category" value={search} onChange={event => setSearch(event.target.value)}
        sx={{ mb: 1, '& .MuiOutlinedInput-root': { borderRadius: '999px' } }} />
      <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: .5, mb: 1 }}>
        <Chip size="small" label={`All (${all.length})`} variant={reason === 'all' ? 'filled' : 'outlined'} onClick={() => setReason('all')} />
        {(Object.keys(counts) as ImportStepKey[]).map(key => <Chip key={key} size="small" label={`${importStepLabels[key]} (${counts[key]})`}
          variant={reason === key ? 'filled' : 'outlined'} color="warning" onClick={() => setReason(key)} />)}
      </Stack>
      {rows.error && <Alert severity="error" sx={{ mb: 1 }}>{apiError(rows.error)}</Alert>}
      <Box sx={{ ...scrollSx, display: 'flex', flexDirection: 'column', gap: .5, pr: .25 }}>
        {!rows.isLoading && !rows.error && !all.length && <Alert severity="success">Every product in the vendor feed is in CIXCI.</Alert>}
        {!!all.length && !list.length && <Typography color="text.secondary" sx={{ p: 2, textAlign: 'center' }}>No rows match.</Typography>}
        {list.map(row => <Button key={row.id} color="inherit" data-source-id={row.id} onClick={() => setSelectedId(row.id)}
          sx={{ justifyContent: 'start', textTransform: 'none', gap: 1, p: 1, borderRadius: '12px', flexShrink: 0, border: 1, whiteSpace: 'normal',
            borderColor: selectedId === row.id ? 'primary.main' : 'transparent', bgcolor: selectedId === row.id ? 'action.selected' : 'transparent' }}>
          <Avatar variant="rounded" src={imageUrl(row.image)} sx={{ width: 42, height: 42, borderRadius: '10px', bgcolor: mutedTileBg, color: 'text.secondary', '& img': { objectFit: 'contain' } }}>
            {(row.name || row.sku).slice(0, 1)}</Avatar>
          <Box sx={{ minWidth: 0, textAlign: 'left', flex: 1 }}>
            <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{row.name || 'No name supplied'}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace', display: 'block' }}>{row.sku}</Typography>
            <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: .5, mt: .5 }}>
              <Chip size="small" color="warning" label={importStepLabels[firstStep(row)]} sx={{ height: 20 }} />
              {row.vendor_category && <Chip size="small" variant="outlined" label={row.vendor_category} sx={{ height: 20, maxWidth: 150 }} />}
            </Stack>
          </Box>
        </Button>)}
      </Box>
    </Paper>
    {selected ? <ImportDetail key={selected.id} row={selected} vendor={vendor} onImported={() => setSelectedId(null)} />
      : <Paper variant="outlined" sx={{ ...panel, py: 8, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 1.5, textAlign: 'center' }}>
        <Avatar sx={{ width: 56, height: 56, bgcolor: mutedTileBg, color: 'text.secondary' }}><InventoryIcon /></Avatar>
        <Typography sx={{ fontWeight: 700, fontSize: 15 }}>Select a vendor product</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 440 }}>
          Each import rule is checked step by step with the real importer, without saving anything. Fix what stops it, check again, then import.
        </Typography>
      </Paper>}
  </Box>
}

const stepIcon = (status: ImportStep['status']) => status === 'ok' ? <CheckCircleIcon sx={{ color: 'success.main' }} />
  : status === 'blocked' ? <ErrorIcon sx={{ color: 'error.main' }} /> : status === 'draft' ? <HourglassIcon sx={{ color: 'warning.main' }} />
    : <InfoIcon sx={{ color: 'info.main' }} />
const stepNote: Record<ImportStep['status'], string> = { ok: 'Passes', blocked: 'Stops the import', draft: 'Imports as Draft — finish after import', info: 'Note only' }

function ImportDetail({ row, vendor, onImported }: { row: UnimportedRow; vendor: string; onImported: () => void }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [draft, setDraft] = useState<Corrections>({})
  const [applied, setApplied] = useState<Corrections>({})
  const clean = (values: Corrections) => Object.fromEntries(Object.entries(values).filter(([, value]) => value)) as Corrections
  const pending = JSON.stringify(clean(draft)) !== JSON.stringify(clean(applied))
  const check = useQuery({ queryKey: ['vendor-audit-import-check', row.id, clean(applied)], refetchOnWindowFocus: false, retry: false,
    queryFn: async () => (await api.post<ImportCheck>(base + 'vendor-audit-import-check/', { source_id: row.id, corrections: clean(applied) })).data })
  const importRow = useMutation({
    mutationFn: async () => (await api.post<{ product_id: string | null; status: string | null }>(base + 'vendor-audit-retry-import/',
      { source_id: row.id, corrections: clean(applied) })).data,
    onSuccess: data => {
      if (data.product_id) {
        showSnackbar(data.status === 'draft' ? 'Imported as Draft. Find it under the Draft filter to finish and activate it.' : 'Imported.', 'success')
        onImported()
      } else showSnackbar('Still not imported — see the updated steps.', 'warning')
      void Promise.all(['vendor-audit-unimported', 'vendor-audit', 'vendor-audit-stats', 'catalog-work-counts', 'products', 'vendor-audit-import-check'].map(key =>
        queryClient.invalidateQueries({ queryKey: [key] })))
    },
    onError: error => showSnackbar(apiError(error), 'error'),
  })
  const data = check.data
  const vendorValues = data?.vendor_values || {}
  const stepStatus = (key: ImportStepKey) => data?.steps.find(step => step.key === key)?.status || 'ok'
  const editable = (key: ImportStepKey, fields: (keyof Corrections)[]) => stepStatus(key) === 'blocked' || stepStatus(key) === 'draft'
    || fields.some(field => draft[field])
  const set = (field: keyof Corrections, value: string) => setDraft(current => ({ ...current, [field]: value }))
  const priceField = (field: 'msrp' | 'vendor_wholesale_price_amount' | 'map_price', label: string) =>
    <TextField size="small" type="number" label={label} value={draft[field] || ''} onChange={event => set(field, event.target.value)}
      placeholder={vendorValues[field] != null ? String(vendorValues[field]) : ''} helperText={`Vendor sends: ${vendorValues[field] ?? 'nothing'}`}
      slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 0.01, step: 0.01 } }} sx={{ flex: '1 1 150px' }} />
  const willBeDraft = data?.status_after_import === 'draft'
  const busy = check.isFetching || importRow.isPending
  const missingAnswers = [...new Set((data?.steps.find(step => step.key === 'compatibility')?.issues || [])
    .filter(issue => issue.code === 'COMPATIBILITY_ANSWER_REQUIRED' && issue.field).map(issue => issue.field as string))]
  const [answersOpen, setAnswersOpen] = useState(false)

  return <Paper variant="outlined" sx={{ ...panel, ...paneSx, p: 0 }} data-testid="import-detail">
    <Stack direction="row" spacing={1.5} sx={{ p: 2, pb: 1.5, borderBottom: 1, borderColor: 'divider', alignItems: 'flex-start' }}>
      <Avatar variant="rounded" src={imageUrl(String(vendorValues.image || row.image || ''))} sx={{ width: 56, height: 56, borderRadius: '12px', bgcolor: mutedTileBg, color: 'text.secondary', '& img': { objectFit: 'contain' } }}>
        {(row.name || row.sku).slice(0, 1)}</Avatar>
      <Box sx={{ minWidth: 0, flex: 1 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.3, overflowWrap: 'anywhere' }}>{row.name || 'No name supplied'}</Typography>
        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{row.sku}{row.brand ? ` · ${row.brand}` : ''}{row.vendor_category ? ` · ${row.vendor_category}` : ''}</Typography>
      </Box>
    </Stack>
    <Box sx={{ ...scrollSx, p: 2 }}>
      {check.error && <Alert severity="error" sx={{ mb: 2 }}>{apiError(check.error)}</Alert>}
      {check.isLoading && <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 2 }}><CircularProgress size={18} /><Typography variant="body2">Checking the import rules…</Typography></Stack>}
      {data && <Alert severity={!data.would_create ? 'error' : willBeDraft ? 'warning' : 'success'} sx={{ mb: 2 }} data-testid="import-verdict">
        {!data.would_create ? 'This product cannot be imported yet. Fix the red steps below, check again, then import.'
          : willBeDraft ? (missingAnswers.length ? 'Ready to import as a Draft. Answer the compatibility questions (step 6) to import it as Active instead.'
            : 'Ready to import as a Draft. After import, finish the waiting steps in the Draft filter and activate it.')
            : 'Ready to import. Every required rule passes.'}
      </Alert>}

      {data && <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 1, mb: 2 }}>
        {([['MSRP', 'msrp'], ['Wholesale', 'vendor_wholesale_price_amount'], ['MAP', 'map_price'], ['Launch date', 'launch_date'],
          ['Category', 'vendor_category'], ['Inventory', 'inventory_level'], ['Images', 'image_count']] as const).map(([label, key]) =>
          <Box key={key} sx={{ p: 1, borderRadius: '10px', bgcolor: mutedTileBg, minWidth: 0 }}>
            <Typography variant="caption" color="text.secondary">Vendor {label.toLowerCase()}</Typography>
            <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{vendorValues[key] ?? 'Not supplied'}</Typography>
          </Box>)}
      </Box>}

      {data && <Typography sx={{ fontWeight: 700, fontSize: 13, mb: 1 }}>Import rules, in the order the importer applies them</Typography>}
      <Stack spacing={1} data-testid="import-steps">
        {data?.steps.map((step, index) => <Box key={step.key} data-step={step.key} data-status={step.status}
          sx={{ display: 'flex', gap: 1.25, p: 1.25, borderRadius: '12px', border: 1,
            borderColor: step.status === 'blocked' ? 'error.main' : step.status === 'draft' ? 'warning.main' : 'divider' }}>
          <Box sx={{ pt: .25 }}>{stepIcon(step.status)}</Box>
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', flexWrap: 'wrap' }}>
              <Typography variant="body2" sx={{ fontWeight: 700 }}>{index + 1}. {step.label}</Typography>
              <Typography variant="caption" color="text.secondary">{stepNote[step.status]}</Typography>
            </Stack>
            {step.issues.map((issue, i) => <Typography key={i} variant="body2" sx={{ overflowWrap: 'anywhere' }}>{describeIssue(issue)}</Typography>)}
            {step.help && <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: .25 }}>{step.help}</Typography>}
            {step.key === 'category' && editable('category', ['product_category']) && <TextField select size="small" label="CIXCI category" sx={{ mt: 1, minWidth: 240 }}
              value={draft.product_category || ''} onChange={event => set('product_category', event.target.value)}>
              <MenuItem value=""><em>Use the vendor's category mapping</em></MenuItem>
              {data.categories.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
            </TextField>}
            {step.key === 'launch_date' && editable('launch_date', ['launch_date']) && <TextField size="small" type="date" label="Launch date" sx={{ mt: 1 }}
              value={draft.launch_date || ''} onChange={event => set('launch_date', event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />}
            {step.key === 'prices' && editable('prices', ['msrp', 'vendor_wholesale_price_amount', 'map_price']) && <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: 1, mt: 1 }}>
              {priceField('msrp', 'MSRP')}{priceField('vendor_wholesale_price_amount', 'Vendor wholesale')}{priceField('map_price', 'MAP')}
            </Stack>}
            {step.key === 'brand' && step.status !== 'ok' && <Button size="small" sx={{ mt: .5 }} component={Link}
              to={`/settings/vendor-integrations/${vendor}?tab=brands`}>Open vendor brand settings</Button>}
            {step.key === 'compatibility' && missingAnswers.length > 0 && <Button size="small" variant="contained" color="success" sx={{ mt: 1 }}
              disabled={busy} onClick={() => setAnswersOpen(true)}>Answer and import as Active</Button>}
          </Box>
        </Box>)}
      </Stack>
      {!!Object.keys(clean(applied)).length && <Alert severity="info" sx={{ mt: 2 }}>
        Your values are used instead of the vendor's for this product, now and in later syncs, until you choose "Use vendor values" in the product audit.
        The vendor's original data is kept.
      </Alert>}
    </Box>
    <Stack direction="row" spacing={1} sx={{ p: 1.5, borderTop: 1, borderColor: 'divider', justifyContent: 'flex-end', flexWrap: 'wrap', rowGap: 1 }}>
      {pending && <Typography variant="caption" color="warning.main" sx={{ alignSelf: 'center', mr: 'auto' }}>Check your changes before importing.</Typography>}
      <Button disabled={busy || !pending} onClick={() => setApplied(clean(draft))}>Check with my changes</Button>
      <Button disabled={busy} onClick={() => void check.refetch()}>Check again</Button>
      <Button variant="contained" disabled={busy || pending || !data?.would_create} onClick={() => importRow.mutate()}>
        {importRow.isPending ? 'Importing…' : willBeDraft ? 'Import as Draft' : 'Import'}</Button>
    </Stack>
    {answersOpen && <AnswersDrawer row={row} fields={missingAnswers} corrections={clean(draft)}
      onClose={() => setAnswersOpen(false)} onImported={() => { setAnswersOpen(false); onImported() }} />}
  </Paper>
}

// Side panel: the category's required compatibility answers, then a checked import straight to Active.
function AnswersDrawer({ row, fields, corrections, onClose, onImported }: { row: UnimportedRow; fields: string[]; corrections: Corrections
  onClose: () => void; onImported: () => void }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [blocked, setBlocked] = useState<ImportStep[]>([])
  const complete = fields.every(field => answers[field])
  const run = useMutation({
    mutationFn: async () => {
      const body = { source_id: row.id, corrections: { ...corrections, ...answers } }
      // Same dry run as "Check": nothing is created unless every rule passes for an Active product.
      const result = (await api.post<ImportCheck>(base + 'vendor-audit-import-check/', body)).data
      if (!result.would_create || result.status_after_import !== 'active') return { result, imported: null }
      return { result, imported: (await api.post<{ product_id: string | null; status: string | null }>(base + 'vendor-audit-retry-import/', body)).data }
    },
    onSuccess: ({ result, imported }) => {
      if (imported?.product_id) {
        showSnackbar(imported.status === 'active' ? 'Imported as Active with your answers.' : 'Imported.', 'success')
        void Promise.all(['vendor-audit-unimported', 'vendor-audit', 'vendor-audit-stats', 'catalog-work-counts', 'products', 'vendor-audit-import-check'].map(key =>
          queryClient.invalidateQueries({ queryKey: [key] })))
        onImported()
      } else setBlocked(result.steps.filter(step => step.status === 'blocked' || step.status === 'draft'))
    },
    onError: error => showSnackbar(apiError(error), 'error'),
  })
  return <Drawer anchor="right" open onClose={run.isPending ? undefined : onClose}
    slotProps={{ paper: { sx: { width: { xs: '100%', sm: 440 }, p: 2.5, display: 'flex', flexDirection: 'column', gap: 2 } } }}>
    <Box data-testid="answers-drawer">
      <Typography variant="h6" sx={{ fontWeight: 700 }}>Compatibility answers</Typography>
      <Typography variant="body2" sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{row.name}</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{row.sku}</Typography>
    </Box>
    <Alert severity="info" icon={false}>
      The category needs {fields.map(field => COMPATIBILITY_LABELS[field] || field.replace(/_/g, ' ')).join(', ')}, and the vendor feed does not send
      {fields.length === 1 ? ' it' : ' them'}. Your answers are saved on the product; later vendor syncs do not change them.
    </Alert>
    <CompatibilityFields values={answers} onChange={(field, value) => { setBlocked([]); setAnswers(current => ({ ...current, [field]: value })) }}
      rules={Object.fromEntries(fields.map(field => [field, { mode: 'required' }]))} />
    {!!blocked.length && <Alert severity="error" data-testid="answers-blocked">
      <Typography variant="body2" sx={{ fontWeight: 700, mb: .5 }}>Not imported — these rules still need attention:</Typography>
      {blocked.map(step => <Box key={step.key} sx={{ mb: .5 }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>{step.label}</Typography>
        {step.issues.map((issue, index) => <Typography key={index} variant="caption" sx={{ display: 'block' }}>{describeIssue(issue)}</Typography>)}
      </Box>)}
    </Alert>}
    <Stack direction="row" spacing={1} sx={{ mt: 'auto', justifyContent: 'flex-end' }}>
      <Button disabled={run.isPending} onClick={onClose}>Cancel</Button>
      <Button variant="contained" color="success" disabled={run.isPending || !complete} onClick={() => run.mutate()}>
        {run.isPending ? 'Importing…' : 'Import as Active'}</Button>
    </Stack>
  </Drawer>
}
