import { formatDate } from '../../lib/formatters'

/** A buyer device a product fits, marked when the product is already added (or being added) for it. */
export interface ProductDevice { device_id: string; name: string; added: boolean; added_at?: string | null }

/** "Added 12-07-2026", or "Adding" while its add job still runs, so the buyer sees why it is greyed out. */
export const addedLabel = (device: ProductDevice) => (device.added_at ? `Added ${formatDate(device.added_at)}` : 'Adding')
