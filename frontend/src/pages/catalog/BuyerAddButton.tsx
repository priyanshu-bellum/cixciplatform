import Button from '@mui/material/Button'
import CircularProgress from '@mui/material/CircularProgress'
import Tooltip from '@mui/material/Tooltip'
import AddIcon from '@mui/icons-material/Add'
import CheckIcon from '@mui/icons-material/Check'
import type { BuyerAdder } from './hooks/useBuyerAddProduct'

/**
 * "Add Product" on the buyer's product page. Opened for one device, it adds for that device and
 * then reads "Product Added". With no device in view it opens the device picker, also once added,
 * so the product can be added for another device.
 */
export default function BuyerAddButton({ product, adder }: { product: { id: string; exported_date?: string | null }; adder: BuyerAdder }) {
  const added = adder.isAdded(product)
  const adding = adder.addingId === product.id
  const more = added && !adder.deviceId
  return (
    <Tooltip title={more ? 'Add it for another device' : ''}>
      <span>
        <Button
          variant={added ? 'outlined' : 'contained'}
          color={added ? 'success' : 'primary'}
          disabled={(added && !more) || !!adder.addingId}
          onClick={() => adder.add(product.id)}
          startIcon={added ? <CheckIcon /> : adding ? <CircularProgress size={14} color="inherit" /> : <AddIcon />}
          sx={{ borderRadius: '999px', textTransform: 'none', fontWeight: 600, px: 2.25, height: 36 }}
        >
          {added ? 'Product Added' : adding ? 'Adding…' : 'Add Product'}
        </Button>
      </span>
    </Tooltip>
  )
}
