import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Autocomplete from '@mui/material/Autocomplete'
import TextField from '@mui/material/TextField'
import MenuItem from '@mui/material/MenuItem'
import Select from '@mui/material/Select'
import FormControl from '@mui/material/FormControl'
import InputLabel from '@mui/material/InputLabel'
import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Alert from '@mui/material/Alert'
import Collapse from '@mui/material/Collapse'
import PublicIcon from '@mui/icons-material/Public'
import StorefrontIcon from '@mui/icons-material/StorefrontOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'

import { type MarketValue, type Purpose, type MarketScope, type MarketOwner, type PolicyRow } from './deviceMarket'

const KINDS = [{ value: 'carrier', label: 'Carrier' }, { value: 'mvno', label: 'MVNO' }, { value: 'retailer', label: 'Retailer' }, { value: 'private_label', label: 'Private label' }]
const USES: { purpose: Purpose; label: string; help: string }[] = [
  { purpose: 'ACCESSORY_SUPPORT', label: 'Accessory support', help: 'Who can add it to My Devices and sell its compatible accessories.' },
  { purpose: 'DEVICE_SALES', label: 'Device sales', help: 'Who may sell the phone itself. Nobody can until Device Sales subscriptions exist on CIXCI.' },
  { purpose: 'BYOD_SUPPORT', label: 'BYOD support', help: 'Recorded for later: BYOD is not available on CIXCI yet.' },
]
type BrandForm = { id?: string; name: string; kind: string; linked_company: string | null }
type BuyerCompany = { id: string; name: string }
const blankBrand = (): BrandForm => ({ name: '', kind: 'carrier', linked_company: null })

const RULES: Record<string, string> = {
  allow_all: 'Every buyer', owner_and_retailers: "Retailers and the brand's own company", owner_only: "Only the brand's own company", deny: 'Nobody',
}

function defaultRule(scope: MarketScope, purpose: Purpose) {
  if (purpose === 'DEVICE_SALES') return 'deny'
  return scope === 'GLOBAL' ? 'allow_all' : 'owner_and_retailers'
}

/**
 * Market scope of a canonical device (BR-DEV-010): Global, or Carrier/MVNO-specific with its brand,
 * and who may use it for accessory support, device sales and BYOD. One device record either way.
 */
export default function DeviceMarketFields({ value, onChange, deviceId, withUses = true }: {
  value: MarketValue; onChange: (next: MarketValue) => void; deviceId?: string
  /** Off where only the scope and brand can be saved (Missing Devices). */
  withUses?: boolean
}) {
  const queryClient = useQueryClient()
  const [showUses, setShowUses] = useState(false)
  const [newBrand, setNewBrand] = useState<BrandForm | null>(null)
  const owners = useQuery<MarketOwner[]>({ queryKey: ['market-owners'], queryFn: () => api.get('/devices/market-owners/').then(r => r.data) })
  const stored = useQuery<PolicyRow[]>({
    queryKey: ['device-purpose-policies', deviceId], enabled: !!deviceId,
    queryFn: () => api.get(`/devices/devices/${deviceId}/`).then(r => r.data.purpose_policies || []),
  })
  const buyers = useQuery<BuyerCompany[]>({
    queryKey: ['buyer-companies-for-brands'], enabled: !!newBrand,
    queryFn: async () => {
      const data = (await api.get('/tenant/companies/', { params: { company_type: 'buyer', paginate: 'false' } })).data
      return (Array.isArray(data) ? data : data.results || []).map((row: BuyerCompany) => ({ id: row.id, name: row.name }))
    },
  })
  const create = useMutation({
    mutationFn: ({ id, ...brand }: BrandForm) =>
      (id ? api.patch(`/devices/market-owners/${id}/`, brand) : api.post('/devices/market-owners/', brand)).then(r => r.data as MarketOwner),
    onSuccess: owner => {
      void queryClient.invalidateQueries({ queryKey: ['market-owners'] })
      onChange({ ...value, ownerId: owner.id })
      setNewBrand(null)
    },
  })
  const active = (owners.data || []).filter(owner => owner.is_active || owner.id === value.ownerId)
  const owner = active.find(item => item.id === value.ownerId) || null
  const brand = owner?.name || 'the brand'
  const ruleOf = (purpose: Purpose) => {
    const changed = value.policies[purpose]
    if (changed) return changed.rule
    const row = (stored.data || []).find(item => item.purpose === purpose)
    return row && !row.is_default ? row.rule : 'default'
  }
  const effective = (purpose: Purpose) => { const rule = ruleOf(purpose); return rule === 'default' ? defaultRule(value.scope, purpose) : rule }
  const reasonOf = (purpose: Purpose) => value.policies[purpose]?.reason ?? (stored.data || []).find(item => item.purpose === purpose)?.reason ?? ''
  const setRule = (purpose: Purpose, rule: string, reason = reasonOf(purpose)) =>
    onChange({ ...value, policies: { ...value.policies, [purpose]: { rule, reason } } })
  const accessory = effective('ACCESSORY_SUPPORT')
  const who = accessory === 'allow_all' ? 'every buyer' : accessory === 'owner_and_retailers' ? `retailers and ${brand}'s own company`
    : accessory === 'owner_only' ? `only ${brand}'s own company` : 'no buyer'

  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: '12px', p: 1.75 }}>
      <Typography sx={{ fontWeight: 700, fontSize: 14 }}>Market & eligibility</Typography>
      <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mb: 1.25 }}>
        Is this device sold everywhere, or branded for one carrier or MVNO? It stays one device record either way.
      </Typography>
      <ToggleButtonGroup exclusive size="small" value={value.scope} onChange={(_, scope) => scope && onChange({ ...value, scope })} sx={{ mb: 1.25, flexWrap: 'wrap' }}>
        <ToggleButton value="GLOBAL" sx={{ textTransform: 'none', gap: 0.75 }}><PublicIcon fontSize="small" /> Global</ToggleButton>
        <ToggleButton value="CARRIER_BUYER_SPECIFIC" sx={{ textTransform: 'none', gap: 0.75 }}><StorefrontIcon fontSize="small" /> Carrier/MVNO-specific</ToggleButton>
      </ToggleButtonGroup>
      <Collapse in={value.scope === 'CARRIER_BUYER_SPECIFIC'}>
        <Autocomplete
          size="small" options={active} value={owner} loading={owners.isLoading}
          getOptionLabel={option => option.name} isOptionEqualToValue={(a, b) => a.id === b.id}
          onChange={(_, picked) => onChange({ ...value, ownerId: picked?.id ?? null })}
          renderOption={(props, option) => (
            <li {...props} key={option.id}>
              <Box>
                <Typography sx={{ fontSize: 14 }}>{option.name}</Typography>
                <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                  {KINDS.find(kind => kind.value === option.kind)?.label}{option.linked_company_name ? ` · linked to ${option.linked_company_name}` : ''}
                </Typography>
              </Box>
            </li>
          )}
          noOptionsText={<Button size="small" onClick={() => { create.reset(); setNewBrand(blankBrand()) }}>Add a new brand</Button>}
          renderInput={params => <TextField {...params} label="Carrier / MVNO / brand *" placeholder="e.g. Cricket, Boost Mobile"
            helperText="A brand label; it does not need to be a CIXCI buyer." />}
        />
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 0.5 }}>
          <Button size="small" sx={{ textTransform: 'none' }} onClick={() => { create.reset(); setNewBrand(blankBrand()) }}>+ Add a new brand</Button>
          {owner && (
            <Button size="small" sx={{ textTransform: 'none' }}
              onClick={() => { create.reset(); setNewBrand({ id: owner.id, name: owner.name, kind: owner.kind, linked_company: owner.linked_company ?? null }) }}>
              Edit {owner.name}
            </Button>
          )}
        </Box>
      </Collapse>
      <Alert severity="info" icon={false} sx={{ mt: 1, py: 0.25, fontSize: 13 }}>
        <strong>Accessory support:</strong> {who} can add it to My Devices and sell its compatible accessories.
        {value.scope === 'CARRIER_BUYER_SPECIFIC' && ' Other carriers and MVNOs do not see it.'} Nobody can sell the device itself.
      </Alert>
      {withUses && (
      <Button size="small" onClick={() => setShowUses(open => !open)} sx={{ mt: 0.75, textTransform: 'none', px: 0.5 }}>
        {showUses ? 'Hide who may use this device' : 'Change who may use this device'}
      </Button>
      )}
      <Collapse in={withUses && showUses}>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, mt: 1 }}>
          {USES.map(use => {
            const rule = ruleOf(use.purpose)
            return (
              <Box key={use.purpose}>
                <FormControl size="small" fullWidth>
                  <InputLabel>{use.label}</InputLabel>
                  <Select label={use.label} value={rule} onChange={event => setRule(use.purpose, String(event.target.value))}>
                    <MenuItem value="default">Default — {use.purpose === 'DEVICE_SALES' ? 'Not authorized' : RULES[defaultRule(value.scope, use.purpose)]}</MenuItem>
                    {Object.entries(RULES).map(([key, label]) => (
                      <MenuItem key={key} value={key}>{use.purpose === 'DEVICE_SALES' && key === 'allow_all' ? 'Buyers with a Device Sales subscription' : label}</MenuItem>
                    ))}
                  </Select>
                </FormControl>
                <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.25 }}>{use.help}</Typography>
                {rule !== 'default' && (
                  <TextField size="small" fullWidth sx={{ mt: 0.75 }} label="Reason or contract reference" value={reasonOf(use.purpose)}
                    onChange={event => setRule(use.purpose, rule, event.target.value)} />
                )}
              </Box>
            )
          })}
        </Box>
      </Collapse>

      <Dialog open={!!newBrand} onClose={() => !create.isPending && setNewBrand(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{newBrand?.id ? 'Edit brand' : 'Add a brand'}</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>
            A carrier, MVNO, retailer or private-label brand. It is a label only; no buyer company is created.
          </Typography>
          {create.isError && <Alert severity="error" sx={{ mb: 1.5 }}>{errorText(create.error, 'The brand could not be saved.')}</Alert>}
          <TextField autoFocus fullWidth size="small" label="Brand name" value={newBrand?.name || ''} sx={{ mb: 1.5 }}
            onChange={event => setNewBrand(prev => prev && { ...prev, name: event.target.value })} />
          <FormControl size="small" fullWidth>
            <InputLabel>Kind</InputLabel>
            <Select label="Kind" value={newBrand?.kind || 'carrier'} onChange={event => setNewBrand(prev => prev && { ...prev, kind: String(event.target.value) })}>
              {KINDS.map(kind => <MenuItem key={kind.value} value={kind.value}>{kind.label}</MenuItem>)}
            </Select>
          </FormControl>
          <Autocomplete
            size="small" sx={{ mt: 1.5 }} options={buyers.data || []} loading={buyers.isLoading}
            value={(buyers.data || []).find(company => company.id === newBrand?.linked_company) || null}
            getOptionLabel={option => option.name} isOptionEqualToValue={(a, b) => a.id === b.id}
            onChange={(_, picked) => setNewBrand(prev => prev && { ...prev, linked_company: picked?.id ?? null })}
            renderInput={params => <TextField {...params} label="Linked buyer company (optional)"
              helperText="If this brand is a buyer on CIXCI, pick its company. That company becomes the brand's own company and can use the brand's devices." />}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setNewBrand(null)} disabled={create.isPending}>Cancel</Button>
          <Button variant="contained" disabled={!newBrand?.name.trim() || create.isPending} onClick={() => newBrand && create.mutate(newBrand)}>
            {create.isPending ? 'Saving…' : newBrand?.id ? 'Save brand' : 'Add brand'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
