// Market scope values of a device and what a save sends (BR-DEV-010).

export type MarketScope = 'GLOBAL' | 'CARRIER_BUYER_SPECIFIC'
export type Purpose = 'ACCESSORY_SUPPORT' | 'BYOD_SUPPORT' | 'DEVICE_SALES'
export interface MarketOwner { id: string; name: string; kind: string; is_active: boolean; linked_company?: string | null; linked_company_name?: string | null }
export interface MarketValue {
  scope: MarketScope
  ownerId: string | null
  /** Only the uses the admin changed; the others keep their stored rule. */
  policies: Partial<Record<Purpose, { rule: string; reason: string }>>
}
export interface PolicyRow { purpose: Purpose; rule: string; is_default: boolean; reason: string }

export const newMarket = (): MarketValue => ({ scope: 'GLOBAL', ownerId: null, policies: {} })
export const marketFrom = (device: { market_scope?: string; market_owner?: string | null } | null): MarketValue =>
  ({ scope: device?.market_scope === 'CARRIER_BUYER_SPECIFIC' ? 'CARRIER_BUYER_SPECIFIC' : 'GLOBAL', ownerId: device?.market_owner ?? null, policies: {} })

/** Fields to send with a device save (BR-DEV-010). */
export function marketPayload(value: MarketValue) {
  return {
    market_scope: value.scope,
    market_owner: value.scope === 'CARRIER_BUYER_SPECIFIC' ? value.ownerId : null,
    purpose_policies: value.policies,
  }
}

export function marketError(value: MarketValue) {
  return value.scope === 'CARRIER_BUYER_SPECIFIC' && !value.ownerId ? 'Choose the carrier, MVNO or brand of a carrier/MVNO-specific device.' : ''
}

