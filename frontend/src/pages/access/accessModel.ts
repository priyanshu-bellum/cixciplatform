// Shared shapes and rules of the Access & Permissions page (BR-TEN-006).

export interface Cap {
  code: string
  name: string
  description: string
  audience: 'buyer' | 'vendor' | 'both' | 'admin'
  group: string
  kind: 'view' | 'change'
  requires: string[]
  default_for: string[]
}

export interface Catalog { groups: string[]; capabilities: Cap[] }

export interface AccessUser {
  membership_id: string | null
  user_id: string
  email: string
  name: string
  status: string
  is_active: boolean
  is_company_admin: boolean
  assigned: string[]
}

export interface CompanyAccess {
  company: { id: string; name: string; company_type: string; buyer_type: string | null; status: string }
  granted: string[]
  defaults: string[]
  allowed: string[]
  users: AccessUser[]
}

export type Level = 'none' | 'view' | 'full' | 'custom'

export const LEVEL_LABEL: Record<Level, string> = { none: 'No access', view: 'View only', full: 'Full access', custom: 'Custom' }
export const AUDIENCE_LABEL: Record<string, string> = { buyer: 'Buyers', vendor: 'Vendors', both: 'Buyers & vendors', admin: 'CIXCI admins only' }

/** One area (group) of the permissions a company may have. */
export interface Area { group: string; caps: Cap[]; codes: string[]; viewCodes: string[] }

export function areasOf(catalog: Catalog, allowed: Set<string>): Area[] {
  return catalog.groups.map(group => {
    const caps = catalog.capabilities.filter(cap => cap.group === group && allowed.has(cap.code))
    return { group, caps, codes: caps.map(cap => cap.code), viewCodes: caps.filter(cap => cap.kind === 'view').map(cap => cap.code) }
  }).filter(area => area.caps.length > 0)
}

export function levelOf(area: Area, have: Set<string>): Level {
  const on = area.codes.filter(code => have.has(code))
  if (!on.length) return 'none'
  if (on.length === area.codes.length) return 'full'
  if (area.viewCodes.length && on.length === area.viewCodes.length && area.viewCodes.every(code => have.has(code))) return 'view'
  return 'custom'
}

export function withLevel(draft: Set<string>, area: Area, level: Exclude<Level, 'custom'>): Set<string> {
  const next = new Set([...draft].filter(code => !area.codes.includes(code)))
  const add = level === 'full' ? area.codes : level === 'view' ? area.viewCodes : []
  add.forEach(code => next.add(code))
  return next
}

/** Switch a permission on together with the view permissions it needs (unless `given` already has them). */
export function switchOn(draft: Set<string>, cap: Cap, allowed: Set<string>, given: Set<string> = new Set()): Set<string> {
  const next = new Set(draft).add(cap.code)
  cap.requires.filter(code => allowed.has(code) && !given.has(code)).forEach(code => next.add(code))
  return next
}

/** Switch a permission off together with the ones that cannot work without it. Returns what else went off. */
export function switchOff(draft: Set<string>, cap: Cap, caps: Cap[]): { next: Set<string>; alsoOff: Cap[] } {
  const next = new Set(draft)
  next.delete(cap.code)
  const alsoOff = caps.filter(other => next.has(other.code) && other.requires.includes(cap.code))
  alsoOff.forEach(other => next.delete(other.code))
  return { next, alsoOff }
}

export const difference = (a: Iterable<string>, b: Set<string>) => [...a].filter(code => !b.has(code))

export const sameSet = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every(code => b.has(code))

/** "Create purchase orders, Edit purchase orders and 2 more". */
export function nameList(names: string[], max = 4) {
  if (names.length <= max) return names.join(', ')
  return `${names.slice(0, max).join(', ')} and ${names.length - max} more`
}
