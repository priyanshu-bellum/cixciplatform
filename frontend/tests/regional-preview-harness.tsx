// The Regional page as a CIXCI admin, with sample data and no backend, for looking at the Add
// Region steps while developing: run `npm run dev` and open /tests/regional-preview.html. Every
// API call is answered here from memory with the same rules as the server; nothing is sent
// anywhere. Not part of the built app.
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import '../src/index.css'
import api from '../src/lib/apiClient'
import { useAuthStore } from '../src/stores/authStore'
import { CixciThemeProvider } from '../src/theme/ThemeProvider'
import { SnackbarProvider } from '../src/components/feedback/SnackbarProvider'
import RegionalPage from '../src/pages/RegionalPage'

type Row = Record<string, any> // eslint-disable-line @typescript-eslint/no-explicit-any
let next = 1
const id = (prefix: string) => `${prefix}${next++}`
const now = () => new Date().toISOString()

const regions: Row[] = [
  { id: 'r-us', code: 'US', name: 'United States', is_active: true },
  { id: 'r-ca', code: 'CA', name: 'Canada', is_active: true },
  { id: 'r-mx', code: 'MX', name: 'Mexico', is_active: true },
]
const countries = [
  { code: 'CA', alpha3: 'CAN', name: 'Canada' }, { code: 'MX', alpha3: 'MEX', name: 'Mexico' },
  { code: 'GB', alpha3: 'GBR', name: 'United Kingdom' }, { code: 'US', alpha3: 'USA', name: 'United States' },
]
const vendors: Row[] = [
  { id: 'v1', name: 'SaharaCase', display_name: 'SaharaCase', company_type: 'vendor', status: 'active', region_code: 'GA', approved_regions: ['US'] },
  { id: 'v2', name: 'Balaji Wireless', display_name: 'Balaji Wireless', company_type: 'vendor', status: 'active', region_code: 'TX', approved_regions: ['US'] },
]
const centers: Row[] = [
  { id: 'c1', vendor_company: 'v1', vendor_company_name: 'SaharaCase', name: 'SaharaCase Distribution Center', status: 'active', is_primary: true,
    address_line1: '100 Warehouse Way', address_line2: 'Dock 4', city: 'Atlanta', state: 'GA', zip_code: '30301', country_code: 'US', region_code: 'US',
    served_regions: ['US'], contact_name: 'Dana Lee', contact_email: 'dana@saharacase.example', contact_phone: '555-0100', region_configuration_required: false },
  { id: 'c2', vendor_company: 'v2', vendor_company_name: 'Balaji Wireless', name: 'Balaji Wireless Distribution Center', status: 'active', is_primary: true,
    address_line1: '9 Commerce Rd', address_line2: '', city: 'Dallas', state: 'TX', zip_code: '75001', country_code: 'US', region_code: 'US',
    served_regions: ['US'], contact_name: 'Sam Rao', contact_email: 'sam@balaji.example', contact_phone: '555-0144', region_configuration_required: false },
]
const fees: Row[] = [
  { id: 'f1', vendor_company_reference: 'v1', vendor_name: 'SaharaCase', region_code: 'US', fee_amount: '4.0000', currency: 'USD', fee_type: 'flat',
    status: 'active', effective_from: '2026-01-01T00:00:00Z', effective_to: null, product_fees: [] },
]
const products = [
  { id: 'p1', vendor_company_reference: 'v1', sku: 'SC-SCREEN-IPH18', name: 'SaharaCase Glass Screen Protector' },
  { id: 'p2', vendor_company_reference: 'v1', sku: 'SC-SPEAKER-149', name: 'SaharaCase Bluetooth Speaker' },
  { id: 'p3', vendor_company_reference: 'v1', sku: 'SC-CASE-IPH18', name: 'SaharaCase Defense Case' },
  { id: 'p4', vendor_company_reference: 'v2', sku: 'BW-CABLE-C', name: 'Balaji USB-C Cable' },
]
const events: Row[] = []

const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
  const path = (config.url ?? '').replace(/\?.*$/, '')
  const method = (config.method ?? 'get').toLowerCase()
  const query = new URLSearchParams((config.url ?? '').split('?')[1] ?? '')
  const params: Row = { ...Object.fromEntries(query), ...(config.params ?? {}) }
  const body: Row = typeof config.data === 'string' ? JSON.parse(config.data || '{}') : (config.data ?? {})
  const answer = (data: unknown, status = 200): AxiosResponse => {
    if (status >= 400) throw Object.assign(new Error('Request failed'), { response: { status, data: { error: true, status_code: status, detail: data } }, config })
    return { data, status, statusText: 'OK', headers: {}, config }
  }
  const page = (results: Row[]) => answer({ results, next: null })
  await new Promise(resolve => setTimeout(resolve, 150))

  if (path === '/tenant/users/me/') return answer(useAuthStore.getState().user)
  if (path === '/tenant/operating-regions/') return answer(regions)
  if (path === '/tenant/operating-regions/countries/') return answer(countries)
  if (path === '/tenant/companies/') return page(vendors)
  if (path === '/tenant/region-events/') return page(events)
  if (path === '/catalog/products/') {
    const term = String(params.search ?? '').toLowerCase()
    return page(products.filter(row => row.vendor_company_reference === params.vendor_company_reference && (!term || `${row.sku} ${row.name}`.toLowerCase().includes(term))))
  }
  if (path === '/tenant/distribution-centers/') {
    if (method === 'get') return page(centers.filter(row => !params.vendor_company || row.vendor_company === params.vendor_company))
    const vendor = vendors.find(row => row.id === body.vendor_company)
    if (!vendor) return answer({ vendor_company: ['Select a Vendor company.'] }, 400)
    const center = { id: id('c'), vendor_company_name: vendor.name, is_primary: false, region_configuration_required: !(body.served_regions ?? []).length, ...body }
    centers.push(center)
    return answer(center, 201)
  }
  const centerPath = /^\/tenant\/distribution-centers\/([\w-]+)\/$/.exec(path)
  if (centerPath) {
    const center = centers.find(row => row.id === centerPath[1])
    if (!center) return answer('Not found.', 404)
    Object.assign(center, body)
    return answer(center)
  }
  if (path === '/pricing/shipping-fees/') {
    if (method === 'get') return page(fees.filter(row => (!params.vendor_company_reference || row.vendor_company_reference === params.vendor_company_reference)
      && (!params.region_code || row.region_code === params.region_code) && (!params.status || row.status === params.status)))
    if (!body.currency) return answer({ currency: ['Declare the approved fee currency explicitly; no currency is inferred.'] }, 400)
    const fee = { id: id('f'), vendor_name: vendors.find(row => row.id === body.vendor_company_reference)?.name ?? '', effective_from: now(), effective_to: null, ...body,
      product_fees: (body.product_fees ?? []).map((row: Row) => ({ ...row, ...products.find(product => product.id === row.product_reference) })) }
    fees.unshift(fee)
    return answer(fee, 201)
  }
  const feePath = /^\/pricing\/shipping-fees\/([\w-]+)\/$/.exec(path)
  if (feePath) {
    const fee = fees.find(row => row.id === feePath[1])
    if (!fee) return answer('Not found.', 404)
    Object.assign(fee, body, body.product_fees ? { product_fees: body.product_fees.map((row: Row) => ({ ...row, ...products.find(product => product.id === row.product_reference) })) } : {})
    return answer(fee)
  }
  const regionPath = /^\/tenant\/companies\/([\w-]+)\/(add-region|update-regions)\/$/.exec(path)
  if (regionPath) {
    const vendor = vendors.find(row => row.id === regionPath[1]) as Row
    const before = [...vendor.approved_regions]
    if (regionPath[2] === 'update-regions') {
      vendor.approved_regions = before.filter(code => code !== body.region_code)
    } else {
      if (before.includes(body.region_code)) return answer({ region_code: ['This vendor already has this region.'] }, 400)
      const picked = body.distribution_center ?? {}
      let center = centers.find(row => row.id === picked.id && row.vendor_company === vendor.id)
      if (!center) {
        if (picked.id) return answer({ distribution_center: ["Select one of this vendor's distribution centers."] }, 400)
        if (!/^\S+@\S+\.\S+$/.test(picked.contact_email ?? '')) return answer({ distribution_center: { contact_email: ['Enter a valid email address.'] } }, 400)
        center = { id: id('c'), vendor_company: vendor.id, vendor_company_name: vendor.name, status: 'active', is_primary: false, served_regions: [], region_code: picked.country_code, ...picked }
        centers.push(center)
      }
      center.served_regions = [...new Set([...center.served_regions, body.region_code])]
      center.region_configuration_required = false
      if (!body.shipping_fee?.keep_existing) {
        fees.unshift({ id: id('f'), vendor_company_reference: vendor.id, vendor_name: vendor.name, region_code: body.region_code, status: 'active', effective_from: now(), effective_to: null,
          ...body.shipping_fee, product_fees: (body.shipping_fee.product_fees ?? []).map((row: Row) => ({ ...row, ...products.find(product => product.id === row.product_reference) })) })
      }
      vendor.approved_regions = [...before, body.region_code]
    }
    const event = { id: id('e'), vendor_company: vendor.id, vendor_company_name: vendor.name, region_code: body.region_code,
      action: regionPath[2] === 'add-region' ? 'region_activated' : 'region_deactivated', regions_before: before, regions_after: vendor.approved_regions,
      affected_buyer_count: 0, reason: body.reason ?? '', created_at: now() }
    events.unshift(event)
    return answer(regionPath[2] === 'add-region' ? { event } : event)
  }
  return answer(`No sample answer for ${method.toUpperCase()} ${path}`, 404)
}

api.defaults.adapter = adapter
localStorage.setItem('access', 'preview')
useAuthStore.setState({
  user: { id: 'u1', email: 'admin@cixci.example', full_name: 'Sample Admin', is_cixci_admin: true, company_name: 'CIXCI', entity_name: 'HQ', company_type: 'cixci_internal' },
  initialized: true, loading: false,
})

const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 5_000 } } })
createRoot(document.getElementById('root') as HTMLElement).render(
  <QueryClientProvider client={client}>
    <CixciThemeProvider>
      <SnackbarProvider>
        <BrowserRouter>
          <div style={{ padding: 24 }}><RegionalPage /></div>
        </BrowserRouter>
      </SnackbarProvider>
    </CixciThemeProvider>
  </QueryClientProvider>,
)
