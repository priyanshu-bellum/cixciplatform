import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import TextField from '@mui/material/TextField'
import InputAdornment from '@mui/material/InputAdornment'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import List from '@mui/material/List'
import ListItemButton from '@mui/material/ListItemButton'
import ListItemText from '@mui/material/ListItemText'
import Typography from '@mui/material/Typography'
import Chip from '@mui/material/Chip'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import Button from '@mui/material/Button'
import Skeleton from '@mui/material/Skeleton'
import FormControlLabel from '@mui/material/FormControlLabel'
import Checkbox from '@mui/material/Checkbox'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Collapse from '@mui/material/Collapse'
import SearchIcon from '@mui/icons-material/Search'
import RestartAltIcon from '@mui/icons-material/RestartAlt'
import UndoIcon from '@mui/icons-material/Undo'
import AdminPanelSettingsIcon from '@mui/icons-material/AdminPanelSettingsOutlined'
import PageHeader from '../components/layout/PageHeader'
import ConfirmDialog from '../components/feedback/ConfirmDialog'
import { useConfirmDialog } from '../hooks/useConfirmDialog'
import api from '../lib/apiClient'
import { errorText } from '../lib/apiErrors'
import { useSnackbar } from '../components/feedback/SnackbarProvider'
import { type Catalog, type CompanyAccess, areasOf, difference, sameSet, switchOff, switchOn } from './access/accessModel'
import CompanyAccessTab from './access/CompanyAccessTab'
import UsersAccessTab from './access/UsersAccessTab'
import AccessHistoryTab from './access/AccessHistoryTab'

interface CompanyRow { id: string; name: string; display_name?: string; company_type: string; status: string }
interface SummaryRow { id: string; added: number; removed: number }
const rows = <T,>(data: unknown): T[] => ((data as { results?: T[] })?.results || (data as T[]) || []) as T[]

/**
 * Access & Permissions (BR-TEN-006): one place where a CIXCI admin sees and changes what a buyer or
 * vendor company, and each of its users, may do — by area level or single permission, reviewed before
 * saving, with the difference from the defaults and the history of changes.
 */
export default function AccessPage() {
  const [search, setSearch] = useState('')
  const [kind, setKind] = useState<'all' | 'buyer' | 'vendor'>('all')
  const [customOnly, setCustomOnly] = useState(false)
  const [selected, setSelected] = useState<string | null>(null)
  const dirty = useRef(false)
  const { dialogProps, confirm } = useConfirmDialog()
  const catalog = useQuery<Catalog>({
    queryKey: ['capability-catalog'], staleTime: 10 * 60_000,
    queryFn: () => api.get('/tenant/capabilities/catalog/').then(r => r.data),
  })
  const companies = useQuery<CompanyRow[]>({
    queryKey: ['access-companies'],
    queryFn: async () => rows<CompanyRow>((await api.get('/tenant/companies/', { params: { paginate: 'false' } })).data),
  })
  const summary = useQuery<SummaryRow[]>({
    queryKey: ['access-summary'],
    queryFn: () => api.get('/tenant/companies/access_summary/').then(r => r.data),
  })
  const changes = useMemo(() => new Map((summary.data || []).map(row => [row.id, row])), [summary.data])
  const visible = useMemo(() => (companies.data || [])
    .filter(company => ['buyer', 'vendor'].includes(company.company_type))
    .filter(company => kind === 'all' || company.company_type === kind)
    .filter(company => !customOnly || ((changes.get(company.id)?.added || 0) + (changes.get(company.id)?.removed || 0)) > 0)
    .filter(company => !search.trim() || `${company.name} ${company.display_name || ''}`.toLowerCase().includes(search.trim().toLowerCase())),
  [companies.data, kind, search, customOnly, changes])

  const choose = async (id: string) => {
    if (id === selected) return
    if (dirty.current && !(await confirm({
      title: 'Leave unsaved changes?',
      message: 'This company has permission changes that are not saved. Open the other company and discard them?',
      confirmLabel: 'Discard changes', cancelLabel: 'Stay here', confirmColor: 'warning',
    }))) return
    dirty.current = false
    setSelected(id)
  }

  return (
    <Box>
      <PageHeader title="Access & Permissions"
        subtitle="Choose what each buyer and vendor company, and each of its users, can do on CIXCI." />
      <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, gap: 2, alignItems: 'flex-start' }}>
        <Paper variant="outlined" sx={{ width: { xs: '100%', md: 320 }, flexShrink: 0, borderRadius: '16px', p: 1.5,
          position: { md: 'sticky' }, top: { md: 80 } }}>
          <TextField size="small" fullWidth placeholder="Search companies" value={search} onChange={e => setSearch(e.target.value)}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
          <ToggleButtonGroup size="small" exclusive fullWidth value={kind} onChange={(_, value) => value && setKind(value)} sx={{ mt: 1.25 }}>
            <ToggleButton value="all">All</ToggleButton>
            <ToggleButton value="buyer">Buyers</ToggleButton>
            <ToggleButton value="vendor">Vendors</ToggleButton>
          </ToggleButtonGroup>
          <FormControlLabel sx={{ mt: 0.5, ml: 0 }} control={<Checkbox size="small" checked={customOnly} onChange={e => setCustomOnly(e.target.checked)} />}
            label={<Typography sx={{ fontSize: 13 }}>Only companies changed from default</Typography>} />
          <List dense sx={{ maxHeight: { md: 'calc(100vh - 300px)' }, overflowY: 'auto' }}>
            {companies.isLoading && Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} height={40} />)}
            {visible.map(company => {
              const diff = changes.get(company.id)
              const custom = !!diff && diff.added + diff.removed > 0
              return (
                <ListItemButton key={company.id} selected={company.id === selected} onClick={() => choose(company.id)} sx={{ borderRadius: 1.5, gap: 1 }}>
                  <ListItemText primary={company.display_name || company.name}
                    secondary={`${company.company_type === 'buyer' ? 'Buyer' : 'Vendor'}${company.status !== 'active' ? ` · ${company.status}` : ''}`}
                    slotProps={{ primary: { noWrap: true, sx: { fontWeight: 600, fontSize: 14 } } }} />
                  {diff && (custom
                    ? <Chip size="small" color="warning" variant="outlined" label={`Custom ${diff.added ? `+${diff.added}` : ''}${diff.added && diff.removed ? ' ' : ''}${diff.removed ? `−${diff.removed}` : ''}`} sx={{ height: 20, fontSize: 11 }} />
                    : <Chip size="small" variant="outlined" label="Default" sx={{ height: 20, fontSize: 11 }} />)}
                </ListItemButton>
              )
            })}
            {!companies.isLoading && !visible.length && <Typography sx={{ p: 1.5, fontSize: 13, color: 'text.secondary' }}>No companies match.</Typography>}
          </List>
        </Paper>
        <Box sx={{ flex: 1, minWidth: 0, width: '100%' }}>
          {!selected ? (
            <Paper variant="outlined" sx={{ borderRadius: '16px', p: 4, textAlign: 'center' }}>
              <AdminPanelSettingsIcon sx={{ fontSize: 44, color: 'text.disabled' }} />
              <Typography sx={{ mt: 1, fontWeight: 600 }}>Pick a company</Typography>
              <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>Its permissions and its users&apos; permissions show here.</Typography>
            </Paper>
          ) : catalog.data ? (
            <CompanyPanel key={selected} companyId={selected} catalog={catalog.data} onDirty={value => { dirty.current = value }} />
          ) : (
            <Skeleton variant="rounded" height={320} />
          )}
        </Box>
      </Box>
      <ConfirmDialog {...dialogProps} />
    </Box>
  )
}

function CompanyPanel({ companyId, catalog, onDirty }: { companyId: string; catalog: Catalog; onDirty: (dirty: boolean) => void }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [tab, setTab] = useState<'company' | 'users' | 'history'>('company')
  const [filter, setFilter] = useState('')
  const [draft, setDraft] = useState<Set<string> | null>(null)
  const [reviewing, setReviewing] = useState(false)
  const [showDiff, setShowDiff] = useState(false)
  const access = useQuery<CompanyAccess>({
    queryKey: ['company-access', companyId],
    queryFn: () => api.get(`/tenant/companies/${companyId}/access/`).then(r => r.data),
  })
  const byCode = useMemo(() => new Map(catalog.capabilities.map(cap => [cap.code, cap])), [catalog])
  const save = useMutation({
    mutationFn: (codes: string[]) => api.post(`/tenant/companies/${companyId}/set_capabilities/`, { codes }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['company-access', companyId] })
      for (const key of ['access-summary', 'company-access-history']) void queryClient.invalidateQueries({ queryKey: [key] })
      setDraft(null)
      onDirty(false)
      setReviewing(false)
      showSnackbar('Permissions saved.', 'success')
    },
    onError: err => showSnackbar(errorText(err, 'The permissions could not be saved.'), 'error'),
  })

  if (access.isLoading || !access.data) return <Skeleton variant="rounded" height={320} />
  const data = access.data
  const granted = new Set(data.granted)
  const defaults = new Set(data.defaults)
  const allowed = new Set(data.allowed)
  const current = draft ?? granted
  const areas = areasOf(catalog, allowed)
  const update = (next: Set<string>) => { setDraft(next); onDirty(!sameSet(next, granted)) }
  const discard = () => { setDraft(null); onDirty(false) }
  const dirty = !sameSet(current, granted)
  const gained = difference(current, granted).map(code => byCode.get(code)).filter(Boolean)
  const lost = difference(granted, current).map(code => byCode.get(code)).filter(Boolean)
  const extra = difference(current, defaults).filter(code => allowed.has(code))
  const missing = difference(defaults, current)
  const misplaced = data.granted.filter(code => !allowed.has(code)).map(code => byCode.get(code)).filter(Boolean)
  const kindLabel = data.company.company_type === 'buyer' ? 'Buyer' : 'Vendor'
  const onCount = [...current].filter(code => allowed.has(code)).length

  return (
    <Paper variant="outlined" sx={{ borderRadius: '16px', overflow: 'visible' }}>
      <Box sx={{ px: 2.5, pt: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          <Typography sx={{ fontWeight: 700, fontSize: 18 }}>{data.company.name}</Typography>
          <Chip size="small" label={kindLabel} color={data.company.company_type === 'buyer' ? 'info' : 'secondary'} />
          {data.company.buyer_type && <Chip size="small" variant="outlined" label={data.company.buyer_type.replace(/_/g, ' ')} />}
          <Typography sx={{ ml: 'auto', fontSize: 13, color: 'text.secondary' }}>{onCount} of {data.allowed.length} permissions on</Typography>
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', mt: 0.75 }}>
          {extra.length + missing.length === 0 ? (
            <Typography sx={{ fontSize: 13, color: 'success.main' }}>Same as the {kindLabel.toLowerCase()} defaults.</Typography>
          ) : (
            <Button size="small" onClick={() => setShowDiff(value => !value)} sx={{ textTransform: 'none', px: 0.5 }}>
              {extra.length + missing.length} change{extra.length + missing.length === 1 ? '' : 's'} from the defaults {showDiff ? '▴' : '▾'}
            </Button>
          )}
          {extra.length + missing.length > 0 && (
            <Button size="small" startIcon={<RestartAltIcon />} onClick={() => update(new Set(data.defaults))} sx={{ textTransform: 'none' }}>
              Back to defaults
            </Button>
          )}
        </Box>
        <Collapse in={showDiff && extra.length + missing.length > 0}>
          <Box sx={{ mt: 0.5, mb: 1, p: 1.25, border: 1, borderColor: 'divider', borderRadius: '12px' }}>
            {[...extra.map(code => ({ code, on: true })), ...missing.map(code => ({ code, on: false }))].map(({ code, on }) => {
              const cap = byCode.get(code)
              if (!cap) return null
              return (
                <Box key={code} sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 0.25 }}>
                  <Typography sx={{ fontSize: 13, flex: 1 }}>
                    <Box component="span" sx={{ color: on ? 'success.main' : 'error.main', fontWeight: 600 }}>{on ? 'Added' : 'Removed'}</Box>
                    {' '}{cap.name} <Box component="span" sx={{ color: 'text.secondary' }}>· {cap.group}</Box>
                  </Typography>
                  <Button size="small" startIcon={<UndoIcon />} sx={{ textTransform: 'none' }}
                    onClick={() => update(on ? switchOff(current, cap, catalog.capabilities).next : switchOn(current, cap, allowed))}>
                    Undo
                  </Button>
                </Box>
              )
            })}
          </Box>
        </Collapse>
      </Box>
      <Tabs value={tab} onChange={(_, value) => setTab(value)} sx={{ px: 1.5, borderBottom: 1, borderColor: 'divider' }}>
        <Tab value="company" label="Company access" />
        <Tab value="users" label={`Users (${data.users.length})`} />
        <Tab value="history" label="History" />
      </Tabs>
      <Box sx={{ p: 2.5 }}>
        {tab === 'company' && (
          <>
            <TextField size="small" fullWidth placeholder="Find an area or permission" value={filter} onChange={e => setFilter(e.target.value)} sx={{ mb: 2 }}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
            <CompanyAccessTab areas={areas} draft={current} defaults={defaults} allowed={allowed} filter={filter} kindLabel={kindLabel}
              misplaced={misplaced as NonNullable<typeof misplaced[number]>[]} onChange={update} onNotice={text => showSnackbar(text, 'info')} />
          </>
        )}
        {tab === 'users' && (
          <UsersAccessTab users={data.users} areas={areas} companyGranted={granted} allowedCodes={allowed}
            onSaved={() => {
              void queryClient.invalidateQueries({ queryKey: ['company-access', companyId] })
              void queryClient.invalidateQueries({ queryKey: ['company-access-history'] })
              showSnackbar('User permissions saved.', 'success')
            }} />
        )}
        {tab === 'history' && <AccessHistoryTab companyId={companyId} />}
      </Box>

      {dirty && (
        <Paper elevation={6} sx={{ position: 'sticky', bottom: 16, mx: 2.5, mb: 2, px: 2, py: 1.25, borderRadius: '14px',
          display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', zIndex: 5 }}>
          <Typography sx={{ fontWeight: 600, fontSize: 14, flex: 1 }}>
            {gained.length + lost.length} unsaved change{gained.length + lost.length === 1 ? '' : 's'}
          </Typography>
          <Button onClick={discard} disabled={save.isPending}>Discard</Button>
          <Button variant="contained" onClick={() => setReviewing(true)} disabled={save.isPending}>Review & save</Button>
        </Paper>
      )}

      <Dialog open={reviewing} onClose={() => !save.isPending && setReviewing(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Save changes for {data.company.name}?</DialogTitle>
        <DialogContent dividers>
          <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>This applies to every user of {data.company.name}.</Typography>
          {misplaced.some(cap => cap && current.has(cap.code)) && (
            <Typography sx={{ fontSize: 13, color: 'warning.main', mb: 1.5 }}>
              Permissions not meant for {kindLabel.toLowerCase()}s are switched off when you save.
            </Typography>
          )}
          {gained.length > 0 && (
            <Box sx={{ mb: 1.5 }}>
              <Typography sx={{ fontWeight: 700, fontSize: 14, color: 'success.main' }}>They will be able to:</Typography>
              {gained.map(cap => cap && <Typography key={cap.code} sx={{ fontSize: 13 }}>• {cap.name} <Box component="span" sx={{ color: 'text.secondary' }}>({cap.group})</Box></Typography>)}
            </Box>
          )}
          {lost.length > 0 && (
            <Box>
              <Typography sx={{ fontWeight: 700, fontSize: 14, color: 'error.main' }}>They will no longer be able to:</Typography>
              {lost.map(cap => cap && <Typography key={cap.code} sx={{ fontSize: 13 }}>• {cap.name} <Box component="span" sx={{ color: 'text.secondary' }}>({cap.group})</Box></Typography>)}
            </Box>
          )}
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={() => setReviewing(false)} disabled={save.isPending}>Back</Button>
          <Button variant="contained" disabled={save.isPending} onClick={() => save.mutate([...current].filter(code => allowed.has(code)))}>
            {save.isPending ? 'Saving…' : 'Save changes'}
          </Button>
        </DialogActions>
      </Dialog>
    </Paper>
  )
}
