import { useState, useEffect } from 'react'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import TextField from '@mui/material/TextField'
import Stack from '@mui/material/Stack'
import FormControlLabel from '@mui/material/FormControlLabel'
import Radio from '@mui/material/Radio'
import RadioGroup from '@mui/material/RadioGroup'
import FormControl from '@mui/material/FormControl'
import FormLabel from '@mui/material/FormLabel'
import Typography from '@mui/material/Typography'
import Stepper from '@mui/material/Stepper'
import Step from '@mui/material/Step'
import StepLabel from '@mui/material/StepLabel'
import Alert from '@mui/material/Alert'
import api from '../../lib/apiClient'
import { useQuery } from '@tanstack/react-query'
import MenuItem from '@mui/material/MenuItem'
import { apiError } from '../../hooks/useCompatibilityOptions'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import { formatCurrency } from '../../lib/formatters'
import DistributionCenterFields from './DistributionCenterFields'
import { centerAddress, centerProblem, emptyCenter, type CenterForm, type CenterRow, type FeeRow, type RegionRow } from './regionalForms'
import ShippingFeeFields from './ShippingFeeFields'
import { emptyFee, feeLabel, feePayload, feeProblem, type FeeForm } from './regionalForms'

interface RegionUpdateDialogProps {
  open: boolean
  onClose: () => void
  onSaved: () => void
  companyId: string
  companyName?: string
  approvedRegions?: string[]
}

const NEW_CENTER = '__new__'
const STEPS = ['Region', 'Distribution center', 'Shipping fee']

export default function RegionUpdateDialog({ open, onClose, onSaved, companyId, companyName, approvedRegions = [] }: RegionUpdateDialogProps) {
  const { showSnackbar } = useSnackbar()
  const [submitting, setSubmitting] = useState(false)
  const [step, setStep] = useState(0)
  const [action, setAction] = useState<'activate' | 'deactivate'>('activate')
  const [regionCode, setRegionCode] = useState('')
  const [reason, setReason] = useState('')
  const [centerId, setCenterId] = useState('')
  const [center, setCenter] = useState<CenterForm>(emptyCenter())
  const [keepFee, setKeepFee] = useState(true)
  const [fee, setFee] = useState<FeeForm>(emptyFee())
  const [problem, setProblem] = useState('')

  const { data: regions = [] } = useQuery({ queryKey: ['operating-regions'], enabled: open, queryFn: async () => (await api.get('/tenant/operating-regions/')).data })
  const { data: centers = [] } = useQuery({
    queryKey: ['distribution-centers', 'vendor', companyId], enabled: open,
    queryFn: async () => {
      const { data } = await api.get('/tenant/distribution-centers/', { params: { vendor_company: companyId } })
      return ((data.results ?? data) as CenterRow[]).filter((row) => row.status !== 'retired')
    },
  })
  // A fee already active for this vendor and region can be kept instead of entered again.
  const { data: currentFees = [] } = useQuery({
    queryKey: ['shipping-fees', 'vendor', companyId, regionCode], enabled: open && !!regionCode && action === 'activate',
    queryFn: async () => {
      const { data } = await api.get('/pricing/shipping-fees/', { params: { vendor_company_reference: companyId, region_code: regionCode, status: 'active' } })
      const now = Date.now()
      return ((data.results ?? data) as FeeRow[]).filter((row) => new Date(row.effective_from).getTime() <= now && (!row.effective_to || new Date(row.effective_to).getTime() > now))
    },
  })
  const currentFee = currentFees.length === 1 ? currentFees[0] : null

  useEffect(() => {
    if (open) {
      setStep(0); setAction('activate'); setRegionCode(''); setReason('')
      setCenterId(''); setCenter(emptyCenter()); setKeepFee(true); setFee(emptyFee()); setProblem('')
    }
  }, [open])

  const adding = action === 'activate'
  const regionName = (regions as RegionRow[]).find((region) => region.code === regionCode)?.name || regionCode
  const selectable = (regions as RegionRow[]).filter((region) => adding
    ? region.is_active && !approvedRegions.includes(region.code)
    : approvedRegions.includes(region.code))
  const selectedCenter = (centers as CenterRow[]).find((row) => row.id === centerId)

  const fail = (message: string) => { setProblem(message); return false }

  const removeRegion = async () => {
    setSubmitting(true)
    try {
      await api.post(`/tenant/companies/${companyId}/update-regions/`, { action: 'deactivate', region_code: regionCode, reason })
      showSnackbar(`${regionName} removed from ${companyName || 'the vendor'}`, 'success')
      onSaved(); onClose()
    } catch (err) {
      setProblem(apiError(err))
    } finally { setSubmitting(false) }
  }

  const addRegion = async () => {
    setSubmitting(true)
    try {
      await api.post(`/tenant/companies/${companyId}/add-region/`, {
        region_code: regionCode, reason,
        distribution_center: centerId === NEW_CENTER ? center : { id: centerId },
        shipping_fee: currentFee && keepFee ? { keep_existing: true } : feePayload(fee),
      })
      showSnackbar(`${regionName} added to ${companyName || 'the vendor'}`, 'success')
      onSaved(); onClose()
    } catch (err) {
      setProblem(apiError(err))
    } finally { setSubmitting(false) }
  }

  const handleNext = (e: React.FormEvent) => {
    e.preventDefault()
    setProblem('')
    if (step === 0) {
      if (!regionCode) return fail('Select the region.')
      if (!adding) return void removeRegion()
      // A new center for this region starts in the region's own country.
      setCenter((current) => current.address_line1 ? current : { ...current, country_code: regionCode })
      return setStep(1)
    }
    if (step === 1) {
      if (!centerId) return fail('Select the distribution center that ships to this region, or add a new one.')
      if (centerId === NEW_CENTER) {
        const missing = centerProblem(center, true)
        if (missing) return fail(missing)
      }
      return setStep(2)
    }
    if (!(currentFee && keepFee)) {
      const missing = feeProblem(fee)
      if (missing) return fail(missing)
    }
    void addRegion()
  }

  const nextLabel = submitting ? 'Saving...'
    : step === 0 ? (adding ? 'Add Region' : 'Remove Region')
      : step === 1 ? (centerId === NEW_CENTER ? 'Create' : 'Update')
        : 'Save and add region'

  return (
    <Dialog open={open} onClose={onClose} maxWidth={step === 0 ? 'xs' : 'sm'} fullWidth>
      <form onSubmit={handleNext} noValidate>
        <DialogTitle>{step === 0 ? 'Update Regions' : `Add ${regionName}`}</DialogTitle>
        <DialogContent dividers>
          {adding && (
            <Stepper activeStep={step} alternativeLabel sx={{ mb: 2 }}>
              {STEPS.map((label) => <Step key={label}><StepLabel>{label}</StepLabel></Step>)}
            </Stepper>
          )}
          {problem && <Alert severity="error" sx={{ mb: 2 }}>{problem}</Alert>}

          {step === 0 && (
            <Stack spacing={2} sx={{ mt: 1 }}>
              {companyName && (
                <Typography variant="body2" color="text.secondary">
                  Updating regions for <strong>{companyName}</strong>
                </Typography>
              )}
              <FormControl>
                <FormLabel>Action</FormLabel>
                <RadioGroup row value={action} onChange={(e) => { setAction(e.target.value as 'activate' | 'deactivate'); setRegionCode('') }}>
                  <FormControlLabel value="activate" control={<Radio size="small" />} label="Add Region" />
                  <FormControlLabel value="deactivate" control={<Radio size="small" />} label="Remove Region" />
                </RadioGroup>
              </FormControl>
              <TextField select label="Operating Region" required fullWidth size="small" value={regionCode}
                onChange={(e) => setRegionCode(e.target.value)}
                helperText={selectable.length ? undefined : adding ? 'Every registered region is already added. Register a country under Country Setup first.' : 'This vendor has no region to remove.'}>
                {selectable.map((region) => <MenuItem key={region.id} value={region.code}>{region.name} ({region.code})</MenuItem>)}
              </TextField>
              <TextField label="Reason (optional)" fullWidth size="small" multiline rows={3} value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={adding ? 'Why is this region being added?' : 'Why is this region being removed?'} />
            </Stack>
          )}

          {step === 1 && (
            <Stack spacing={2}>
              <Typography variant="body2" color="text.secondary">
                Which distribution center ships to <strong>{regionName}</strong>? Use one {companyName || 'the vendor'} already has, or add a new one.
              </Typography>
              <TextField label="Vendor" fullWidth size="small" value={companyName || ''} disabled />
              <TextField select label="Distribution center" required fullWidth size="small" value={centerId}
                onChange={(e) => setCenterId(e.target.value)}>
                {(centers as CenterRow[]).map((row) => (
                  <MenuItem key={row.id} value={row.id}>{row.name}{row.region_code ? ` (${row.region_code})` : ''}</MenuItem>
                ))}
                <MenuItem value={NEW_CENTER}>+ Add a new distribution center</MenuItem>
              </TextField>
              {selectedCenter && (
                <Alert severity="info" icon={false}>
                  <Typography variant="body2" sx={{ fontWeight: 500 }}>{selectedCenter.name}</Typography>
                  <Typography variant="body2">{centerAddress(selectedCenter) || 'No address saved'}</Typography>
                  <Typography variant="caption" color="text.secondary">
                    This center will also ship to {regionName}. Nothing else about it changes.
                  </Typography>
                </Alert>
              )}
              {centerId === NEW_CENTER && (
                <DistributionCenterFields value={center} contactRequired
                  onChange={(patch) => setCenter((current) => ({ ...current, ...patch }))} />
              )}
            </Stack>
          )}

          {step === 2 && (
            <Stack spacing={2}>
              <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
                <TextField label="Vendor" fullWidth size="small" value={companyName || ''} disabled />
                <TextField label="Region" fullWidth size="small" value={`${regionName} (${regionCode})`} disabled />
              </Stack>
              {currentFee && (
                <FormControl>
                  <FormLabel>This vendor already has an active shipping fee for {regionName}</FormLabel>
                  <RadioGroup value={keepFee ? 'keep' : 'change'} onChange={(e) => setKeepFee(e.target.value === 'keep')}>
                    <FormControlLabel value="keep" control={<Radio size="small" />}
                      label={`Keep it: ${feeLabel(currentFee.fee_type)}, ${formatCurrency(currentFee.fee_amount, currentFee.currency)}`} />
                  </RadioGroup>
                  <Typography variant="caption" color="text.secondary">To change it, edit it under Shipping Fees after the region is added.</Typography>
                </FormControl>
              )}
              {!currentFee && (
                <ShippingFeeFields value={fee} vendorId={companyId} onChange={(patch) => setFee((current) => ({ ...current, ...patch }))} />
              )}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          {step > 0 && <Button onClick={() => { setProblem(''); setStep(step - 1) }} disabled={submitting} sx={{ mr: 'auto' }}>Back</Button>}
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={submitting} color={adding ? 'primary' : 'error'}>
            {nextLabel}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
