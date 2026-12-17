import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import Checkbox from '@mui/material/Checkbox'
import Chip from '@mui/material/Chip'
import FormControlLabel from '@mui/material/FormControlLabel'
import Typography from '@mui/material/Typography'
import Alert from '@mui/material/Alert'
import Skeleton from '@mui/material/Skeleton'
import Box from '@mui/material/Box'
import api from '../../lib/apiClient'
import { type ProductDevice, addedLabel } from './buyerDevices'
import type { BuyerAdder } from './hooks/useBuyerAddProduct'

/**
 * Which of the buyer's devices a product is added for, when no device is in view (BR-EXP-002):
 * only the chosen devices go out as the product's compatibility. Devices it is already added for
 * are shown as added.
 */
export default function BuyerDevicePicker({ adder }: { adder: BuyerAdder }) {
  const productId = adder.picking
  const { data, isLoading } = useQuery<{ devices: ProductDevice[] }>({
    queryKey: ['buyer-product-devices', productId],
    queryFn: () => api.get('/catalog/export-jobs/product_devices/', { params: { product_id: productId } }).then(r => r.data),
    enabled: !!productId,
  })
  // Rendered with key={product id}, so the choice starts empty for each product.
  const [chosen, setChosen] = useState<string[]>([])
  const devices = data?.devices || []
  const open = devices.filter(device => !device.added)
  const toggle = (id: string) => setChosen(prev => (prev.includes(id) ? prev.filter(value => value !== id) : [...prev, id]))
  const adding = !!productId && adder.addingId === productId

  return (
    <Dialog open={!!productId} onClose={adding ? undefined : adder.closePicker} maxWidth="xs" fullWidth>
      <DialogTitle sx={{ pb: 0.5 }}>Add for which device?</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          Only the devices you choose are sent as this product&apos;s compatibility.
        </Typography>
        {isLoading ? (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} variant="rounded" height={28} />)}
          </Box>
        ) : !devices.length ? (
          <Alert severity="info">This product fits none of the devices in your portfolio.</Alert>
        ) : (
          <Box sx={{ display: 'flex', flexDirection: 'column' }}>
            {devices.map(device => (
              <Box key={device.device_id} sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                <FormControlLabel
                  label={device.name}
                  control={<Checkbox size="small" checked={device.added || chosen.includes(device.device_id)}
                    disabled={device.added || adding} onChange={() => toggle(device.device_id)} />}
                />
                {device.added && <Chip label={addedLabel(device)} size="small" color="success" variant="outlined" />}
              </Box>
            ))}
            {!open.length && <Alert severity="success" sx={{ mt: 1 }}>Already added for every device it fits.</Alert>}
          </Box>
        )}
        {adder.error && <Alert severity="error" sx={{ mt: 1.5 }}>{adder.error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={adder.closePicker} disabled={adding}>Cancel</Button>
        <Button variant="contained" disabled={!chosen.length || adding}
          onClick={() => productId && adder.addFor(productId, chosen)}>
          {adding ? 'Adding…' : chosen.length > 1 ? `Add for ${chosen.length} devices` : 'Add Product'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
