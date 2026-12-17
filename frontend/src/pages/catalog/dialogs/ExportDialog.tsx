import { useState, useEffect, useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Select from '@mui/material/Select'
import MenuItem from '@mui/material/MenuItem'
import FormControl from '@mui/material/FormControl'
import InputLabel from '@mui/material/InputLabel'
import FormControlLabel from '@mui/material/FormControlLabel'
import Checkbox from '@mui/material/Checkbox'
import Alert from '@mui/material/Alert'
import IconButton from '@mui/material/IconButton'
import Chip from '@mui/material/Chip'
import LinearProgress from '@mui/material/LinearProgress'
import CloseIcon from '@mui/icons-material/Close'
import FileDownloadIcon from '@mui/icons-material/FileDownload'
import api from '../../../lib/apiClient'
import { errorText } from '../../../lib/apiErrors'
import { type ProductDevice, addedLabel } from '../buyerDevices'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
interface ExportDialogProps {
  open: boolean
  onClose: () => void
  onExported: (addedIds: string[]) => void
  selectedProductIds: string[]
  tab: string
  user?: any
  /** Buyers: devices ticked at first (the list's device filter). */
  deviceIds?: string[]
  /** Buyers: the portfolio devices to choose from. */
  devices?: { device_id: string; name: string }[]
}

const FORMAT_OPTIONS = [
  { value: 'csv', label: 'CSV' },
  { value: 'xlsx', label: 'XLSX (Excel)' },
]

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------
export default function ExportDialog({
  open,
  onClose,
  onExported,
  selectedProductIds,
  tab,
  user,
  deviceIds,
  devices,
}: ExportDialogProps) {
  const isBuyer = user?.company_type === 'buyer'
  // The buyer ticks the devices the products are added for; only these go out as their
  // compatibility (BR-EXP-002). One product: only the devices it fits, marked when already added.
  // The parent remounts this dialog on open (key), so the ticks start from the device filter.
  const single = isBuyer && open && selectedProductIds.length === 1 ? selectedProductIds[0] : null
  const productDevices = useQuery<{ devices: ProductDevice[] }>({
    queryKey: ['buyer-product-devices', single],
    queryFn: () => api.get('/catalog/export-jobs/product_devices/', { params: { product_id: single } }).then(r => r.data),
    enabled: !!single,
  })
  const choices = single ? productDevices.data?.devices || [] : (devices || []).map(device => ({ ...device, added: false }))
  const [chosen, setChosen] = useState<string[]>(deviceIds || [])
  // One device to choose from: nothing to choose, the products are added for it (client, 2026-12-17).
  const onlyDevice = choices.length === 1 ? choices[0] : null
  const ticked = onlyDevice ? (onlyDevice.added ? [] : [onlyDevice.device_id])
    : chosen.filter(id => choices.some(device => device.device_id === id && !device.added))
  const toggle = (id: string) => setChosen(prev => (prev.includes(id) ? prev.filter(value => value !== id) : [...prev, id]))
  const [format, setFormat] = useState('csv')
  const [includeIncompatible, setIncludeIncompatible] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  // Reset state when dialog opens
  useEffect(() => {
    if (open) {
      setFormat('csv')
      setIncludeIncompatible(false)
      setExporting(false)
      setError(null)
      setSuccess(null)
    }
  }, [open])

  const handleExport = useCallback(async () => {
    setExporting(true)
    setError(null)
    setSuccess(null)

    try {
      const payload: Record<string, any> = {
        format,
        include_incompatible: includeIncompatible,
        product_ids: selectedProductIds,
        device_ids: isBuyer ? ticked : undefined,
      }

      const { data } = await api.post('/catalog/export-jobs/create_job/', payload)
      const skipped: string[] = data?.already_added || []
      const unfit: string[] = data?.not_for_devices || []
      const added = selectedProductIds.filter(id => !skipped.includes(id) && !unfit.includes(id))

      setSuccess(isBuyer
        ? `${added.length || 'The'} product${added.length === 1 ? '' : 's'} being added.${skipped.length
          ? ` ${skipped.length} ${skipped.length === 1 ? 'was' : 'were'} already added and skipped.` : ''}${unfit.length
          ? ` ${unfit.length} ${unfit.length === 1 ? 'does' : 'do'} not fit the chosen devices and ${unfit.length === 1 ? 'was' : 'were'} skipped.` : ''}`
        : 'Export job created successfully. You will be notified when it is ready.')
      onExported(added)
    } catch (err: any) {
            setError(errorText(err, 'Failed to create export job'))
    } finally {
      setExporting(false)
    }
  }, [format, includeIncompatible, selectedProductIds, onExported, ticked, isBuyer])

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <FileDownloadIcon />
          {isBuyer ? 'Add Products' : 'Export Products'}
        </Box>
        <IconButton onClick={onClose} size="small">
          <CloseIcon />
        </IconButton>
      </DialogTitle>

      <DialogContent dividers>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: 0.5 }}>
          {/* Selection info */}
          <Typography variant="body2" color="textSecondary">
            {selectedProductIds.length > 0
              ? isBuyer
                ? `${selectedProductIds.length} product(s) selected to add.`
                : `${selectedProductIds.length} product(s) selected for export from the "${tab}" tab.`
              : isBuyer
                ? 'All compatible products will be added.'
                : `All products in the "${tab}" tab will be exported.`}
          </Typography>
          {/* Only these devices go out as the products' compatibility (BR-EXP-002). */}
          {isBuyer && onlyDevice && (
            onlyDevice.added
              ? <Alert severity="success">Already added for {onlyDevice.name} ({addedLabel(onlyDevice).toLowerCase()}).</Alert>
              : <Typography variant="body2">For <strong>{onlyDevice.name}</strong>.</Typography>
          )}
          {isBuyer && !onlyDevice && (
            <Box>
              <Typography variant="subtitle2" sx={{ fontWeight: 650 }}>Add for which device?</Typography>
              <Typography variant="caption" color="text.secondary">
                Only the devices you tick are sent as the products&apos; compatibility.
              </Typography>
              {single && productDevices.isLoading ? (
                <LinearProgress sx={{ mt: 1 }} />
              ) : !choices.length ? (
                <Alert severity="info" sx={{ mt: 1 }}>{single ? 'This product fits none of your portfolio devices.' : 'No devices in your portfolio.'}</Alert>
              ) : (
                <Box sx={{ display: 'flex', flexDirection: 'column', mt: 0.5, maxHeight: 260, overflowY: 'auto' }}>
                  {choices.map(device => (
                    <Box key={device.device_id} sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                      <FormControlLabel label={device.name} control={
                        <Checkbox size="small" checked={device.added || chosen.includes(device.device_id)}
                          disabled={device.added || exporting || !!success} onChange={() => toggle(device.device_id)} />} />
                      {device.added && <Chip label={addedLabel(device)} size="small" color="success" variant="outlined" />}
                    </Box>
                  ))}
                </Box>
              )}
            </Box>
          )}

          {/* Format select — hidden for buyers (API-only) */}
          {!isBuyer && (
            <FormControl fullWidth size="small">
              <InputLabel>Export Format</InputLabel>
              <Select
                value={format}
                label="Export Format"
                onChange={(e) => setFormat(e.target.value)}
              >
                {FORMAT_OPTIONS.map((opt) => (
                  <MenuItem key={opt.value} value={opt.value}>
                    {opt.label}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          )}

          {/* Include incompatible checkbox */}
          <FormControlLabel
            control={
              <Checkbox
                checked={includeIncompatible}
                onChange={(e) => setIncludeIncompatible(e.target.checked)}
              />
            }
            label="Include incompatible products"
          />

          {/* Status messages */}
          {error && <Alert severity="error">{error}</Alert>}
          {success && <Alert severity="success">{success}</Alert>}
          {exporting && <LinearProgress />}
        </Box>
      </DialogContent>

      <DialogActions sx={{ px: 3, py: 1.5 }}>
        <Button onClick={onClose} disabled={exporting}>
          {success ? 'Close' : 'Cancel'}
        </Button>
        {!success && (
          <Button
            variant="contained"
            onClick={handleExport}
            disabled={exporting || (isBuyer && !ticked.length)}
            startIcon={<FileDownloadIcon />}
          >
            {exporting ? 'Processing...' : isBuyer ? 'Add Products' : 'Export'}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  )
}
