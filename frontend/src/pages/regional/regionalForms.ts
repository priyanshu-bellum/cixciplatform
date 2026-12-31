// Form shapes and checks shared by the Add Region steps and the regional dialogs.

export type RegionRow = { id: string; code: string; name: string; is_active: boolean }
export type VendorRow = { id: string; name: string; approved_regions?: string[] }
export type FeeRow = { id: string; fee_type: string; fee_amount: string; currency: string; effective_from: string; effective_to: string | null }

export type CenterRow = Partial<CenterForm> & { id: string; region_code?: string; status?: string; served_regions?: string[]; is_primary?: boolean; vendor_company?: string }

export type CenterForm = {
  name: string; address_line1: string; address_line2: string; city: string; state: string; zip_code: string
  country_code: string; contact_name: string; contact_email: string; contact_phone: string
}

export const emptyCenter = (country = 'US'): CenterForm => ({
  name: '', address_line1: '', address_line2: '', city: '', state: '', zip_code: '', country_code: country,
  contact_name: '', contact_email: '', contact_phone: '',
})

export const centerFrom = (row: CenterRow): CenterForm => ({
  name: row.name || '', address_line1: row.address_line1 || '', address_line2: row.address_line2 || '',
  city: row.city || '', state: row.state || '', zip_code: row.zip_code || '', country_code: row.country_code || 'US',
  contact_name: row.contact_name || '', contact_email: row.contact_email || '', contact_phone: row.contact_phone || '',
})

/** What a new center still needs before it can be saved; '' when complete. */
export const centerProblem = (center: CenterForm, contactRequired: boolean) => {
  if (!center.name.trim()) return 'Give the distribution center a name.'
  if (!center.address_line1.trim()) return 'Enter the distribution center address.'
  if (contactRequired && (!center.contact_name.trim() || !center.contact_email.trim() || !center.contact_phone.trim())) {
    return 'A new distribution center needs a point of contact: name, email and phone.'
  }
  return ''
}

export const centerAddress = (row: CenterRow) =>
  [row.address_line1, row.address_line2, row.city, [row.state, row.zip_code].filter(Boolean).join(' '), row.country_code].filter(Boolean).join(', ')

export type ProductFee = { product_reference: string; sku: string; name: string; fee_amount: string }
export type FeeForm = { fee_type: string; fee_amount: string; currency: string; product_fees: ProductFee[] }

export const emptyFee = (): FeeForm => ({ fee_type: 'flat', fee_amount: '', currency: '', product_fees: [] })

export const feeLabel = (type: string) =>
  ({ flat: 'Flat fee', per_product: 'By product', per_unit: 'Per unit', percentage: 'Percentage of order' } as Record<string, string>)[type] || type

/** What the fee still needs before it can be saved; '' when complete. */
export const feeProblem = (fee: FeeForm) => {
  if (!fee.currency.trim()) return 'Enter the fee currency, for example USD.'
  if (fee.fee_amount === '' || Number(fee.fee_amount) < 0) {
    return fee.fee_type === 'per_product' ? 'Enter the fee for products that are not listed (0 or more).' : 'Enter the fee amount (0 or more).'
  }
  if (fee.fee_type === 'per_product' && fee.product_fees.some((row) => row.fee_amount === '' || Number(row.fee_amount) < 0)) {
    return 'Every listed product needs a fee of 0 or more.'
  }
  return ''
}

export const feePayload = (fee: FeeForm) => ({
  fee_type: fee.fee_type, fee_amount: fee.fee_amount, currency: fee.currency.trim().toUpperCase(),
  product_fees: fee.fee_type === 'per_product'
    ? fee.product_fees.map((row) => ({ product_reference: row.product_reference, fee_amount: row.fee_amount })) : [],
})
