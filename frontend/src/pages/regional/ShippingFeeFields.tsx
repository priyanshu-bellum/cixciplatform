import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import Autocomplete from '@mui/material/Autocomplete'
import Box from '@mui/material/Box'
import FormControl from '@mui/material/FormControl'
import FormControlLabel from '@mui/material/FormControlLabel'
import FormLabel from '@mui/material/FormLabel'
import IconButton from '@mui/material/IconButton'
import Radio from '@mui/material/Radio'
import RadioGroup from '@mui/material/RadioGroup'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import DeleteIcon from '@mui/icons-material/DeleteOutlined'
import api from '../../lib/apiClient'
import { useDebouncedValue } from '../../hooks/useDebouncedValue'
import { feeLabel, type FeeForm } from './regionalForms'

type CatalogProduct = { id: string; sku?: string; name?: string }

interface Props {
  value: FeeForm
  onChange: (patch: Partial<FeeForm>) => void
  vendorId: string
}

export default function ShippingFeeFields({ value, onChange, vendorId }: Props) {
  const [search, setSearch] = useState('')
  const term = useDebouncedValue(search, 300)
  const byProduct = value.fee_type === 'per_product'
  const { data: found = [], isFetching } = useQuery({
    queryKey: ['shipping-fee-products', vendorId, term], enabled: byProduct && !!vendorId, staleTime: 30_000,
    queryFn: async () => {
      const { data } = await api.get('/catalog/products/', { params: { vendor_company_reference: vendorId, search: term || undefined, page_size: 25 } })
      return (data.results ?? data) as CatalogProduct[]
    },
  })
  const chosen = new Set(value.product_fees.map((row) => row.product_reference))
  const setRow = (id: string, amount: string) =>
    onChange({ product_fees: value.product_fees.map((row) => row.product_reference === id ? { ...row, fee_amount: amount } : row) })
  // Older fees may be per unit or a percentage; they stay selectable only while they are the saved basis.
  const legacy = !['flat', 'per_product'].includes(value.fee_type)

  return (
    <Stack spacing={2}>
      <FormControl>
        <FormLabel>How is shipping charged?</FormLabel>
        <RadioGroup row value={value.fee_type} onChange={(e) => onChange({ fee_type: e.target.value })}>
          <FormControlLabel value="flat" control={<Radio size="small" />} label="Flat fee" />
          <FormControlLabel value="per_product" control={<Radio size="small" />} label="By product" />
          {legacy && <FormControlLabel value={value.fee_type} control={<Radio size="small" />} label={feeLabel(value.fee_type)} />}
        </RadioGroup>
        <Typography variant="caption" color="text.secondary">
          {byProduct ? 'Each product can have its own fee, for example 5 for a screen protector and 10 for a speaker.'
            : 'One fee for this region, whatever the product.'}
        </Typography>
      </FormControl>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label={byProduct ? 'Fee for products not listed below' : 'Fee amount'} required fullWidth size="small" type="number"
          slotProps={{ htmlInput: { step: '0.01', min: '0' } }} value={value.fee_amount}
          onChange={(e) => onChange({ fee_amount: e.target.value })} />
        <TextField label="Currency" required size="small" value={value.currency} placeholder="USD" sx={{ width: { sm: 140 } }}
          onChange={(e) => onChange({ currency: e.target.value.toUpperCase() })} slotProps={{ htmlInput: { maxLength: 3 } }} />
      </Stack>
      {byProduct && (
        <Box>
          <Autocomplete
            options={found.filter((product) => !chosen.has(product.id))}
            value={null as CatalogProduct | null} inputValue={search} loading={isFetching} blurOnSelect clearOnBlur={false}
            onInputChange={(_, text, reason) => { if (reason !== 'reset') setSearch(text) }}
            onChange={(_, product) => {
              if (!product) return
              onChange({ product_fees: [...value.product_fees, { product_reference: product.id, sku: product.sku || '', name: product.name || '', fee_amount: '' }] })
              setSearch('')
            }}
            filterOptions={(options) => options}
            getOptionLabel={(product) => `${product.sku || ''} ${product.name || ''}`.trim()}
            isOptionEqualToValue={(a, b) => a.id === b.id}
            noOptionsText={vendorId ? 'No products found' : 'Select the vendor first'}
            renderInput={(params) => <TextField {...params} size="small" label="Add a product" placeholder="Search this vendor's products by name or SKU" />}
          />
          <Stack spacing={1} sx={{ mt: 1.5 }}>
            {value.product_fees.map((row) => (
              <Stack key={row.product_reference} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  <Typography variant="body2" noWrap sx={{ fontWeight: 500 }}>{row.name || row.sku || 'Product'}</Typography>
                  <Typography variant="caption" color="text.secondary" noWrap sx={{ display: 'block' }}>{row.sku}</Typography>
                </Box>
                <TextField label="Fee" size="small" type="number" required sx={{ width: 120 }} value={row.fee_amount}
                  slotProps={{ htmlInput: { step: '0.01', min: '0' } }} onChange={(e) => setRow(row.product_reference, e.target.value)} />
                <IconButton size="small" aria-label={`Remove ${row.sku || row.name}`}
                  onClick={() => onChange({ product_fees: value.product_fees.filter((item) => item.product_reference !== row.product_reference) })}>
                  <DeleteIcon fontSize="small" />
                </IconButton>
              </Stack>
            ))}
            {!value.product_fees.length && (
              <Typography variant="caption" color="text.secondary">No product has its own fee yet. Search above to add one.</Typography>
            )}
          </Stack>
        </Box>
      )}
    </Stack>
  )
}
