import { useState, useEffect } from 'react'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import TextField from '@mui/material/TextField'
import Stack from '@mui/material/Stack'
import FormControl from '@mui/material/FormControl'
import InputLabel from '@mui/material/InputLabel'
import Select from '@mui/material/Select'
import MenuItem from '@mui/material/MenuItem'
import Alert from '@mui/material/Alert'
import api from '../../lib/apiClient'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import { useAuthStore } from '../../stores/authStore'
import { useQuery } from '@tanstack/react-query'
import { useSupplierCompanies } from '../../hooks/useSupplierCompanies'
import { apiError } from '../../hooks/useCompatibilityOptions'
import ShippingFeeFields from './ShippingFeeFields'
import { emptyFee, feePayload, feeProblem, type FeeForm, type ProductFee, type RegionRow, type VendorRow } from './regionalForms'

const STATUSES = [
  { value: 'draft', label: 'Draft' },
  { value: 'active', label: 'Active' },
  { value: 'superseded', label: 'Superseded' },
  { value: 'retired', label: 'Retired' },
]

interface ShippingFeeDialogProps {
  open: boolean
  onClose: () => void
  onSaved: () => void
  editItem?: any | null
}

export default function ShippingFeeDialog({ open, onClose, onSaved, editItem }: ShippingFeeDialogProps) {
  const { showSnackbar } = useSnackbar()
  const { user } = useAuthStore()
  const [submitting, setSubmitting] = useState(false)
  const [problem, setProblem] = useState('')

  const [regionCode, setRegionCode] = useState('')
  const [fee, setFee] = useState<FeeForm>(emptyFee())
  const [status, setStatus] = useState('draft')
  const [effectiveFrom, setEffectiveFrom] = useState('')
  const [effectiveTo, setEffectiveTo] = useState('')
  const [supplierId, setSupplierId] = useState('')
  const isAdmin = !!user?.is_cixci_admin
  const { data: suppliers = [] } = useSupplierCompanies(open && isAdmin)
  const { data: regions = [] } = useQuery({ queryKey: ['operating-regions'], enabled: open, queryFn: async () => (await api.get('/tenant/operating-regions/')).data })

  useEffect(() => {
    if (open) {
      setProblem('')
      setSupplierId(editItem?.vendor_company_reference || '')
      if (editItem) {
        setRegionCode(editItem.region_code || '')
        setFee({
          fee_type: editItem.fee_type || 'flat', fee_amount: editItem.fee_amount || '', currency: editItem.currency || '',
          product_fees: (editItem.product_fees || []).map((row: ProductFee) => ({ ...row })),
        })
        setStatus(editItem.status || 'draft')
        setEffectiveFrom(editItem.effective_from ? editItem.effective_from.slice(0, 16) : '')
        setEffectiveTo(editItem.effective_to ? editItem.effective_to.slice(0, 16) : '')
      } else {
        setRegionCode('')
        setFee(emptyFee())
        setStatus('draft')
        setEffectiveFrom('')
        setEffectiveTo('')
      }
    }
  }, [open, editItem])

  const vendorId = isAdmin ? supplierId : user?.company_id || ''

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setProblem('')
    if (isAdmin && !supplierId) return setProblem('Select the vendor.')
    if (!regionCode) return setProblem('Select the operating region.')
    const missing = feeProblem(fee)
    if (missing) return setProblem(missing)

    setSubmitting(true)
    try {
      const payload: Record<string, unknown> = {
        region_code: regionCode,
        ...feePayload(fee),
        status,
        effective_from: effectiveFrom || undefined,
        effective_to: effectiveTo || undefined,
      }

      if (!editItem) {
        if (isAdmin) payload.vendor_company_reference = supplierId
      }

      if (editItem) {
        await api.put(`/pricing/shipping-fees/${editItem.id}/`, payload)
        showSnackbar('Shipping fee updated', 'success')
      } else {
        await api.post('/pricing/shipping-fees/', payload)
        showSnackbar('Shipping fee created', 'success')
      }
      onSaved()
      onClose()
    } catch (err) {
      setProblem(apiError(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={handleSubmit} noValidate>
        <DialogTitle>{editItem ? 'Edit Shipping Fee' : 'Create Shipping Fee'}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 1 }}>
            {problem && <Alert severity="error">{problem}</Alert>}
            {isAdmin && <TextField select label="Vendor" required size="small" value={(suppliers as VendorRow[]).length ? supplierId : ''} disabled={!!editItem}
              onChange={event => { setSupplierId(event.target.value); setFee((current) => ({ ...current, product_fees: [] })) }}>
              {(suppliers as VendorRow[]).map((supplier) => <MenuItem key={supplier.id} value={supplier.id}>{supplier.name}</MenuItem>)}
            </TextField>}
            <TextField
              select
              label="Operating Region"
              required
              fullWidth
              size="small"
              value={(regions as RegionRow[]).length ? regionCode : ''}
              onChange={(e) => setRegionCode(e.target.value)}
            >
              {(regions as RegionRow[]).filter((region) => region.is_active || region.code === regionCode).map((region) => <MenuItem key={region.id} value={region.code} disabled={!region.is_active}>{region.name} ({region.code})</MenuItem>)}
            </TextField>
            <ShippingFeeFields value={fee} vendorId={vendorId} onChange={(patch) => setFee((current) => ({ ...current, ...patch }))} />
            <FormControl size="small" fullWidth>
              <InputLabel>Status</InputLabel>
              <Select value={status} onChange={(e) => setStatus(e.target.value)} label="Status">
                {STATUSES.map((s) => (
                  <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>
                ))}
              </Select>
            </FormControl>
            <Stack direction="row" spacing={2}>
              <TextField
                label="Effective From"
                type="datetime-local"
                fullWidth
                size="small"
                value={effectiveFrom}
                onChange={(e) => setEffectiveFrom(e.target.value)}
                slotProps={{ inputLabel: { shrink: true } }}
              />
              <TextField
                label="Effective To"
                type="datetime-local"
                fullWidth
                size="small"
                value={effectiveTo}
                onChange={(e) => setEffectiveTo(e.target.value)}
                slotProps={{ inputLabel: { shrink: true } }}
              />
            </Stack>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="contained" disabled={submitting}>
            {submitting ? 'Saving...' : editItem ? 'Update' : 'Create'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
