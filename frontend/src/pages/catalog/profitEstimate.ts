import { formatCurrency } from '../../lib/formatters'

// Estimated gross profit / margin computed by the Pricing service (TASK-078).
// The server sends it to a signed-in buyer only; the UI never recalculates it.
export interface ProfitEstimate {
  basis: 'msrp'
  retail_price: string | null
  profit_per_unit: string | null
  margin_percent: string | null
  reason: string | null
}

export const PROFIT_LABEL = 'Estimated Gross Profit / Unit'
export const MARGIN_LABEL = 'Estimated Gross Margin (%)'
export const BASIS_LABEL = 'Estimated at MSRP'
export const PROFIT_HELPER = 'Estimate excludes shipping, taxes, processing fees, returns and other costs.'

export function profitText(estimate: ProfitEstimate | null | undefined, currency?: string) {
  return estimate?.profit_per_unit != null ? formatCurrency(estimate.profit_per_unit, currency) : 'N/A'
}

export function marginText(estimate: ProfitEstimate | null | undefined) {
  return estimate?.margin_percent != null ? `${estimate.margin_percent}%` : 'N/A'
}
