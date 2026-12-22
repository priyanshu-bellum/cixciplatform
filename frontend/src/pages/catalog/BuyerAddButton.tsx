import Button from '@mui/material/Button'
import Tooltip from '@mui/material/Tooltip'
import AddIcon from '@mui/icons-material/Add'
import CheckIcon from '@mui/icons-material/Check'
import type { BuyerAdder } from './hooks/useBuyerAddProduct'

/**
 * "Add Product" on the buyer's product page: puts the product in the selection drawer at the bottom of
 * the page, where its devices are shown and the selection is added. Opened for one device and already
 * added for it, it reads "Product Added"; with no device in view it can still be chosen for another device.
 */
export default function BuyerAddButton({ product, adder }: { product: { id: string; exported_date?: string | null }; adder: BuyerAdder }) {
  const added = adder.isAdded(product)
  const selected = adder.isSelected(product.id)
  const more = added && !adder.deviceId
  const label = selected ? 'Selected' : added ? 'Product Added' : 'Add Product'
  return (
    <Tooltip title={selected ? 'In your selection below; click to take it out' : more ? 'Add it for another device' : ''}>
      <span>
        <Button
          variant={selected || added ? 'outlined' : 'contained'}
          color={added && !selected ? 'success' : 'primary'}
          disabled={added && !more && !selected}
          onClick={() => adder.add(product.id)}
          startIcon={selected || added ? <CheckIcon /> : <AddIcon />}
          sx={{ borderRadius: '999px', textTransform: 'none', fontWeight: 600, px: 2.25, height: 36 }}
        >
          {label}
        </Button>
      </span>
    </Tooltip>
  )
}
