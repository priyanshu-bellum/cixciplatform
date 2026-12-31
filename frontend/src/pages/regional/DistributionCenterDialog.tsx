import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import TextField from '@mui/material/TextField'
import Stack from '@mui/material/Stack'
import MenuItem from '@mui/material/MenuItem'
import Alert from '@mui/material/Alert'
import api from '../../lib/apiClient'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'
import { useAuthStore } from '../../stores/authStore'
import { useSupplierCompanies } from '../../hooks/useSupplierCompanies'
import { errorText } from '../../lib/apiErrors'
import DistributionCenterFields from './DistributionCenterFields'
import { centerFrom, centerProblem, emptyCenter, type CenterForm, type RegionRow, type VendorRow } from './regionalForms'

const DC_STATUSES = [
  { value: 'draft', label: 'Draft' },
  { value: 'active', label: 'Active' },
  { value: 'suspended', label: 'Suspended' },
  { value: 'retired', label: 'Retired' },
]

interface DistributionCenterDialogProps {
  open: boolean
  onClose: () => void
  onSaved: () => void
  editItem?: any | null
}

export default function DistributionCenterDialog({ open, onClose, onSaved, editItem }: DistributionCenterDialogProps) {
  const { showSnackbar } = useSnackbar()
  const { user } = useAuthStore()
  const isAdmin = !!user?.is_cixci_admin
  const [submitting, setSubmitting] = useState(false)
  const [problem, setProblem] = useState('')

  const [vendorId, setVendorId] = useState('')
  const [status, setStatus] = useState('active')
  const [center, setCenter] = useState<CenterForm>(emptyCenter())
  const [servedRegions, setServedRegions] = useState<string[]>([])
  const { data: suppliers = [] } = useSupplierCompanies(open && isAdmin)
  const { data: regions = [] } = useQuery({ queryKey: ['operating-regions'], enabled: open, queryFn: async () => (await api.get('/tenant/operating-regions/')).data })

  useEffect(() => {
    if (open) {
      setProblem('')
      setVendorId(editItem?.vendor_company || (isAdmin ? '' : user?.company_id || ''))
      setStatus(editItem?.status || 'active')
      setCenter(editItem ? centerFrom(editItem) : emptyCenter())
      setServedRegions(editItem?.served_regions || [])
    }
  }, [open, editItem, isAdmin, user?.company_id])

  // A center ships to regions its vendor has; a region saved earlier stays listed.
  const vendor = (suppliers as VendorRow[]).find((row) => row.id === vendorId)
  const vendorRegions: string[] = vendor?.approved_regions || []
  const regionChoices = (regions as RegionRow[]).filter((region) => !isAdmin || vendorRegions.includes(region.code) || servedRegions.includes(region.code))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setProblem('')
    if (!vendorId) return setProblem('Select the vendor this distribution center belongs to.')
    const missing = centerProblem(center, !editItem)
    if (missing) return setProblem(missing)

    setSubmitting(true)
    try {
      const payload: Record<string, unknown> = { ...center, status, region_code: center.country_code, served_regions: servedRegions }
      if (editItem) {
        await api.patch(`/tenant/distribution-centers/${editItem.id}/`, payload)
        showSnackbar('Distribution center updated', 'success')
      } else {
        await api.post('/tenant/distribution-centers/', { ...payload, vendor_company: vendorId })
        showSnackbar('Distribution center added', 'success')
      }
      onSaved()
      onClose()
    } catch (err) {
      setProblem(errorText(err, 'Failed to save distribution center'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <form onSubmit={handleSubmit} noValidate>
        <DialogTitle>Distribution Center</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 1 }}>
            {problem && <Alert severity="error">{problem}</Alert>}
            {editItem?.is_primary && (
              <Alert severity="info">This is the vendor's main distribution center from onboarding. Changing the address on the company profile updates it here too.</Alert>
            )}
            {isAdmin && (
              <TextField select label="Vendor" required fullWidth size="small" value={(suppliers as VendorRow[]).length ? vendorId : ''} disabled={!!editItem}
                onChange={(e) => { setVendorId(e.target.value); setServedRegions([]) }}>
                {(suppliers as VendorRow[]).map((supplier) => <MenuItem key={supplier.id} value={supplier.id}>{supplier.name}</MenuItem>)}
              </TextField>
            )}
            <DistributionCenterFields value={center} contactRequired={!editItem}
              onChange={(patch) => setCenter((current) => ({ ...current, ...patch }))} />
            <TextField select label="Ships to regions" fullWidth size="small" value={servedRegions}
              onChange={(e) => setServedRegions(e.target.value as unknown as string[])}
              slotProps={{ select: { multiple: true } }}
              helperText="The vendor regions this center ships to. A new region is added under Company Regions, Update Regions.">
              {regionChoices.map((region) => <MenuItem key={region.id} value={region.code}>{region.name} ({region.code})</MenuItem>)}
            </TextField>
            <TextField select label="Status" fullWidth size="small" value={status} onChange={(e) => setStatus(e.target.value)}>
              {DC_STATUSES.map((s) => <MenuItem key={s.value} value={s.value}>{s.label}</MenuItem>)}
            </TextField>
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
