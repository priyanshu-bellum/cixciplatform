import { useQuery } from '@tanstack/react-query'
import TextField from '@mui/material/TextField'
import Stack from '@mui/material/Stack'
import MenuItem from '@mui/material/MenuItem'
import Typography from '@mui/material/Typography'
import api from '../../lib/apiClient'
import AddressAutocomplete from '../../components/AddressAutocomplete'
import type { CenterForm } from './regionalForms'

const US_STATES = [
  'AL','AK','AZ','AR','CA','CO','CT','DE','FL','GA','HI','ID','IL','IN','IA',
  'KS','KY','LA','ME','MD','MA','MI','MN','MS','MO','MT','NE','NV','NH','NJ',
  'NM','NY','NC','ND','OH','OK','OR','PA','RI','SC','SD','TN','TX','UT','VT',
  'VA','WA','WV','WI','WY','DC',
]

type Country = { code: string; name: string }

interface Props {
  value: CenterForm
  onChange: (patch: Partial<CenterForm>) => void
  contactRequired?: boolean
}

export default function DistributionCenterFields({ value, onChange, contactRequired = false }: Props) {
  const { data: countries = [] } = useQuery<Country[]>({
    queryKey: ['operating-countries'], staleTime: 5 * 60_000,
    queryFn: async () => (await api.get('/tenant/operating-regions/countries/')).data,
  })
  const inUS = value.country_code === 'US'
  // A saved country outside the list (older records) still shows.
  const options = countries.some((country) => country.code === value.country_code) || !value.country_code
    ? countries : [{ code: value.country_code, name: value.country_code }, ...countries]

  return (
    <Stack spacing={2}>
      <TextField label="Distribution center name" required fullWidth size="small" value={value.name}
        onChange={(e) => onChange({ name: e.target.value })} placeholder="e.g. Toronto Warehouse" />
      <Typography variant="caption" color="text.secondary">Address: products ship from here and returns come back here</Typography>
      <AddressAutocomplete
        value={value.address_line1}
        onChange={(text) => onChange({ address_line1: text })}
        onSelect={(parsed) => onChange({
          address_line1: parsed.address1, city: parsed.city, state: parsed.state, zip_code: parsed.zip,
          country_code: parsed.country || value.country_code,
        })}
        placeholder="Start typing address..."
        className="input"
      />
      <TextField label="Address Line 2" fullWidth size="small" value={value.address_line2}
        onChange={(e) => onChange({ address_line2: e.target.value })} placeholder="Suite, unit, floor, etc." />
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="City" fullWidth size="small" value={value.city} onChange={(e) => onChange({ city: e.target.value })} />
        {inUS ? (
          <TextField select label="State" fullWidth size="small" value={US_STATES.includes(value.state) ? value.state : ''}
            onChange={(e) => onChange({ state: e.target.value })}>
            <MenuItem value=""><em>Select</em></MenuItem>
            {US_STATES.map((state) => <MenuItem key={state} value={state}>{state}</MenuItem>)}
          </TextField>
        ) : (
          <TextField label="State / Province" fullWidth size="small" value={value.state}
            onChange={(e) => onChange({ state: e.target.value })} />
        )}
      </Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="ZIP / Postal Code" fullWidth size="small" value={value.zip_code}
          onChange={(e) => onChange({ zip_code: e.target.value })} />
        <TextField select label="Region (country)" fullWidth size="small" value={options.length ? value.country_code : ''}
          onChange={(e) => onChange({ country_code: e.target.value, state: '' })}
          helperText="The country this center stands in">
          {options.map((country) => <MenuItem key={country.code} value={country.code}>{country.name} ({country.code})</MenuItem>)}
        </TextField>
      </Stack>
      <Typography variant="caption" color="text.secondary">
        Point of contact{contactRequired ? ' (required for a new distribution center)' : ''}
      </Typography>
      <TextField label="Contact name" required={contactRequired} fullWidth size="small" value={value.contact_name}
        onChange={(e) => onChange({ contact_name: e.target.value })} />
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="Contact email" type="email" required={contactRequired} fullWidth size="small" value={value.contact_email}
          onChange={(e) => onChange({ contact_email: e.target.value })} />
        <TextField label="Contact phone" required={contactRequired} fullWidth size="small" value={value.contact_phone}
          onChange={(e) => onChange({ contact_phone: e.target.value })} />
      </Stack>
    </Stack>
  )
}
