import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Box, Button, Checkbox, Chip, CircularProgress, Divider, Drawer, FormControlLabel,
  Link, MenuItem, Stack, TextField, Typography, alpha } from '@mui/material'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import CompatibilityFields from '../../components/CompatibilityFields'
import { COMPATIBILITY_LABELS, apiError, normalizedRules, useCompatibilityOptions } from '../../hooks/useCompatibilityOptions'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import DropdownManagerDialog from './dialogs/DropdownManagerDialog'
import DevicePicker from './VendorAuditDevicePicker'
import { RULE_DEPENDENT_KEYS, categoryDeviceTypes, declaredTypeIds } from './compatibilityEntry'
import { deviceId, explicitDevices } from './vendorAuditData'
import type { AuditConfig, AuditDevice, AuditProduct, AuditWriteBody } from './vendorAuditData'

type Rule = { mode?: string; default_value?: string; default?: string; condition_field?: string; condition_values?: string[] }
type DeviceType = { id: string; code: string; name: string }
type Detail = AuditProduct & Record<string, unknown>
type Props = { product: AuditProduct; category: string; configs: AuditConfig[]; scope: string; onClose: () => void }

export default function VendorAuditCategoryDrawer(props: Props) {
  const [saving, setSaving] = useState(false)
  const queryClient = useQueryClient()
  const rulesChanged = useRef(false)
  // Rule edits made from inside the drawer refresh the audit list once it closes, so the open panel is kept.
  const close = () => {
    if (rulesChanged.current) void Promise.all(RULE_DEPENDENT_KEYS.map(key => queryClient.invalidateQueries({ queryKey: [key] })))
    props.onClose()
  }
  const detail = useQuery({ queryKey: ['vendor-audit-product-detail', props.scope, props.product.id],
    queryFn: async () => (await api.get<Detail>(`/catalog/products/${props.product.id}/`)).data })
  return <Drawer anchor="right" open onClose={() => { if (!saving) close() }} slotProps={{ paper: { sx: { width: { xs: '100%', sm: 540 }, maxWidth: '100%' } } }}>
    <Box role="dialog" aria-label="Category compatibility setup" sx={{ p: 3 }}>
      <Typography variant="h6">Category &amp; Compatibility</Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>{props.product.sku} · {props.category}</Typography>
      {detail.isLoading && <CircularProgress size={24} />}
      {detail.error && <Alert severity="error">{apiError(detail.error)}</Alert>}
      {detail.data && <CategoryForm key={props.product.id + ':' + props.category} {...props} onClose={close} detail={detail.data} onBusyChange={setSaving}
        onRulesChanged={() => { rulesChanged.current = true }} />}
      {!detail.data && <Button onClick={close}>Close</Button>}
    </Box>
  </Drawer>
}

function CategoryForm({ product, detail, category, configs, scope, onClose, onBusyChange, onRulesChanged }: Props & { detail: Detail; onBusyChange: (value: boolean) => void; onRulesChanged: () => void }) {
  const queryClient = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const { data: options, isLoading: optionsLoading, error: optionsError } = useCompatibilityOptions()
  const config = configs.find(item => item.field_name === 'product_category' && item.value === category)
  const previousConfig = configs.find(item => item.field_name === 'product_category' && item.value === product.product_category)
  const mode = config?.compatibility_mode === 'explicit' ? 'device_specific' : config?.compatibility_mode
  const rules = normalizedRules(config?.compatibility_rules || {}) as Record<string, Rule>
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(Object.keys(COMPATIBILITY_LABELS).map(field => {
    const previousRule = (previousConfig?.compatibility_rules?.[field] || {}) as Rule
    const wasDeclared = previousRule.mode ? previousRule.mode !== 'hidden' : previousConfig?.accessory_fields?.includes(field)
    return [field, category !== product.product_category && !wasDeclared ? '' : String(detail[field] || '')]
  })))
  const [choice, setChoice] = useState(detail.compatibility_mode === 'universal_device_type' ? 'universal' : 'category')
  const universal = mode === 'universal' || choice === 'universal'
  const supportsModels = !universal && ['device_specific', 'hybrid'].includes(mode || '')
  const types: DeviceType[] = options?.device_types || []
  const eligible: DeviceType[] = categoryDeviceTypes(types, config)
  const savedTypes = Array.isArray(detail.universal_device_type_ids) && detail.universal_device_type_ids.length
    ? detail.universal_device_type_ids as string[] : Array.isArray(detail.compatible_device_types) ? detail.compatible_device_types as string[] : []
  const [typeDraft, setTypeDraft] = useState<string[]>(savedTypes)
  const selectedTypes = declaredTypeIds(typeDraft, types)
  const outOfScope = selectedTypes.filter(id => !eligible.some(type => type.id === id))
  // A saved type may be Inactive (absent from the options list); the product detail still carries its name.
  const typeName = (id: string) => {
    const saved = (detail.universal_device_types as { id: string; name: string; status: string }[] | undefined)?.find(type => type.id === id)
    const name = types.find(type => type.id === id || type.code === id)?.name || saved?.name || 'Unknown Device Type'
    return saved && saved.status !== 'active' ? `${name} (${saved.status.replaceAll('_', ' ')})` : name
  }
  const blockedTypes = universal ? outOfScope : []
  const [devices, setDevices] = useState<AuditDevice[]>(() => explicitDevices(product.device_assertions))
  const [errors, setErrors] = useState<string[]>([])
  const [rulesOpen, setRulesOpen] = useState(false)
  const save = useMutation({ mutationFn: (body: AuditWriteBody) => api.patch(`/catalog/products/${product.id}/`, body),
    onMutate: () => onBusyChange(true),
    onSettled: () => onBusyChange(false),
    onSuccess: async () => {
      showSnackbar('Category and compatibility saved.', 'success')
      await Promise.all(['vendor-audit','vendor-audit-stats','products','compatibility','my-projection',
        'catalog-brand-options','vendor-audit-product-detail'].map(key => queryClient.invalidateQueries({ queryKey: [key] })))
      onClose()
    },
    onError: error => {
      setErrors([apiError(error)])
      void queryClient.invalidateQueries({ queryKey: ['dropdown-configs'] })
      void queryClient.invalidateQueries({ queryKey: ['compatibility-options'] })
    },
  })
  const submit = () => {
    const fields = { ...values }
    const missing: string[] = []
    for (const [field, rule] of Object.entries(rules)) {
      if (!fields[field] && rule.mode === 'defaulted') fields[field] = rule.default_value || rule.default || ''
      const conditional = rule.mode === 'conditional' && (rule.condition_values || []).some(value =>
        value.trim().toLowerCase() === (fields[rule.condition_field || ''] || '').trim().toLowerCase())
      if ((rule.mode === 'required' || conditional) && !fields[field]) missing.push(`${COMPATIBILITY_LABELS[field] || field} requires a declared answer.`)
    }
    if (!config || config.status !== 'active') missing.push('Choose an active configured category.')
    if (universal && !selectedTypes.length) missing.push('Select at least one approved Universal Device Type.')
    if (supportsModels && mode === 'device_specific' && !devices.length) missing.push('Select the exact compatible device models.')
    setErrors(missing)
    if (missing.length) return
    const body: AuditWriteBody = { product_category: category,
      compatibility_mode: universal ? 'universal_device_type' : 'direct_device',
      compatible_device_types: universal ? selectedTypes : [], ...fields }
    if (category !== product.product_category) body.product_category_override = category
    if (supportsModels) Object.assign(body, { device_ids: devices.map(deviceId), compatibility_update_type: 'replace' })
    save.mutate(body)
  }
  const savedRules = async () => {
    onRulesChanged()
    await Promise.all(['dropdown-configs','compatibility-options'].map(key => queryClient.invalidateQueries({ queryKey: [key] })))
    setRulesOpen(false)
  }
  return <Stack spacing={2}>
    <Alert severity="info">Complete this category’s configured fields before saving. Required answers may be No or Not Compatible when accurate.</Alert>
    {errors.map((message, index) => <Alert key={index} severity="error" sx={{ overflowWrap: 'anywhere' }}>{message}</Alert>)}
    {optionsError && <Alert severity="error">{apiError(optionsError)}</Alert>}
    <TextField select label="Product compatibility" size="small" value={universal ? 'universal' : 'category'} disabled={save.isPending}
      onChange={event => { setChoice(event.target.value); setErrors([]) }}>
      {mode !== 'universal' && <MenuItem value="category">Use category compatibility rules</MenuItem>}
      <MenuItem value="universal">Universal Device Types</MenuItem>
    </TextField>
    {universal && <Box>
      <Typography variant="subtitle2">Universal Device Types</Typography>
      <Typography variant="body2" color="text.secondary">Choose the approved types this product supports. Current and future eligible models of those types will be mapped.</Typography>
      {eligible.length > 0 && <Typography variant="caption" color="text.secondary" data-testid="category-allows">
        {category} allows: {eligible.map(type => type.name).join(', ')}
      </Typography>}
      <Stack>
        {eligible.map(type => <FormControlLabel key={type.id} label={type.name} control={<Checkbox disabled={save.isPending}
          slotProps={{ input: { 'aria-label': `Universal ${type.name}` } }}
          checked={selectedTypes.includes(type.id)} onChange={() => { setTypeDraft(selectedTypes.includes(type.id) ? selectedTypes.filter(id => id !== type.id) : [...selectedTypes, type.id]); setErrors([]) }} />} />)}
        {outOfScope.map(id => <OutOfScopeType key={id} id={id} name={typeName(id)} category={category} config={config}
          canAllow={types.some(type => type.id === id)} disabled={save.isPending}
          onRemove={() => { setTypeDraft(selectedTypes.filter(value => value !== id)); setErrors([]) }}
          onAllowed={() => { setErrors([]); void savedRules() }} />)}
      </Stack>
      {!eligible.length && !optionsLoading && <Alert severity="warning">No approved types are configured for this category. Review Category Rules.</Alert>}
    </Box>}
    {supportsModels && <DevicePicker scope={scope} value={devices} onChange={setDevices} disabled={save.isPending}
      eligibleTypeIds={eligible.map(type => type.id)} suggestions={product.payload_devices} />}
    {!universal && mode === 'feature_based' && <Alert severity="info">Feature Based uses the configured fields below. To choose exact models, explicitly change the category rule to Hybrid.</Alert>}
    <Divider />
    <Typography variant="subtitle2">{category} fields</Typography>
    <CompatibilityFields values={values} rules={config?.compatibility_rules || {}} assignedFields={config?.accessory_fields || []}
      onChange={(field, value) => { setValues(current => ({ ...current, [field]: value })); setErrors([]) }} />
    <Button onClick={() => setRulesOpen(true)} disabled={save.isPending}>Edit Category Rules</Button>
    <Typography variant="caption" color="text.secondary">Category rule changes apply to every product in that category and use the existing audited configuration workflow.</Typography>
    <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end' }}>
      <Button disabled={save.isPending} onClick={onClose}>Cancel</Button>
      <Button variant="contained" disabled={save.isPending || optionsLoading || !!optionsError || !config || blockedTypes.length > 0} onClick={submit}>
        {blockedTypes.length === 1 ? `Untick ${typeName(blockedTypes[0])} to save` : blockedTypes.length ? `Untick ${blockedTypes.length} types to save` : 'Save category'}
      </Button>
    </Stack>
    <DropdownManagerDialog open={rulesOpen} onClose={() => setRulesOpen(false)} dropdownConfigs={configs}
      initialCategoryValue={category} deferAuditRefresh onConfigChanged={() => { void savedRules() }} />
  </Stack>
}

type OutOfScopeProps = { id: string; name: string; category: string; config?: AuditConfig; canAllow: boolean
  disabled: boolean; onRemove: () => void; onAllowed: () => void }

// A type saved on the product earlier that the chosen category does not allow. Unticking removes it from
// this product; "Allow for category" is a deliberate, confirmed and audited category rule change.
function OutOfScopeType({ id, name, category, config, canAllow, disabled, onRemove, onAllowed }: OutOfScopeProps) {
  const [confirming, setConfirming] = useState(false)
  const allow = useMutation({
    mutationFn: () => {
      const current = (config?.compatibility_rules?._eligible_type_ids as string[] | undefined) ?? config?.eligible_device_types ?? []
      return api.patch(`/catalog/dropdown-configs/${config?.id}/`, { eligible_device_types: [...new Set([...current, id])] })
    },
    onSuccess: () => { setConfirming(false); onAllowed() },
  })
  const busy = disabled || allow.isPending
  return <Box data-testid="out-of-scope-type" sx={{ ml: -1.25, pl: 1.25, py: .5, borderRadius: 1, bgcolor: theme => alpha(theme.palette.warning.main, .08), borderLeft: 3, borderColor: 'warning.main' }}>
    <Stack direction="row" sx={{ alignItems: 'center', flexWrap: 'wrap', columnGap: 1 }}>
      <FormControlLabel sx={{ mr: 0 }} label={name} control={<Checkbox checked disabled={busy} color="warning"
        slotProps={{ input: { 'aria-label': `Universal ${name} (not allowed here)` } }} onChange={onRemove} />} />
      <Chip size="small" color="warning" variant="outlined" label="Not allowed here" />
    </Stack>
    <Typography variant="caption" color="text.secondary" component="div" sx={{ pl: 4, pb: .5 }}>
      Saved on this product earlier. Untick to remove it
      {canAllow && config?.id ? <> · <Link component="button" type="button" variant="caption" disabled={busy}
        onClick={() => setConfirming(true)} sx={{ verticalAlign: 'baseline' }}>Allow for {category}</Link></> : '.'}
      {!canAllow && ' This type is not Active in Device Types, so it cannot be allowed here.'}
    </Typography>
    {confirming && <Box sx={{ pl: 4, pb: 1 }}>
      <Typography variant="body2">
        All {category} products will be able to choose {name}. Existing products keep their choices; matches are recalculated and the change is audited.
      </Typography>
      {allow.error && <Alert severity="error" sx={{ my: 1 }}>{errorText(allow.error, 'The category could not be updated.')}</Alert>}
      <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
        <Button size="small" variant="contained" disabled={allow.isPending} onClick={() => allow.mutate()}>
          {allow.isPending ? 'Saving…' : `Yes, allow ${name}`}
        </Button>
        <Button size="small" disabled={allow.isPending} onClick={() => setConfirming(false)}>Cancel</Button>
      </Stack>
    </Box>}
  </Box>
}
