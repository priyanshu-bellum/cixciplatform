/** The catalog list a user last looked at (tab, category and other filters, as URL search), kept for the
 * browser session so "Back to catalog" on a product page opened from a link returns to it (client, 2026-12-22). */
const LIST_KEY = 'cixci.catalog.list'

export function rememberCatalogList(search: string) {
  try { sessionStorage.setItem(LIST_KEY, search) } catch { /* storage unavailable: nothing to remember */ }
}

export function lastCatalogList(): string {
  try { return sessionStorage.getItem(LIST_KEY) || '' } catch { return '' }
}
