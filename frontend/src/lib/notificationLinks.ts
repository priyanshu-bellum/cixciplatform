/**
 * Where a dashboard notification opens (user, 2026-12-23: a notification must open what it is about, not the
 * notifications page). Uses the link stored with it, made more precise where the page can show the exact items.
 */
export function notificationTarget(n: { event_type?: string; link?: string | null }): string | null {
  const link = (n.link || '').trim()
  if (!link || link === '/notifications') return null
  // Vendor import review: open Vendor Audit on the products that need review (older notifications lack the filter).
  if (n.event_type === 'integration.vendor_catalog.review_required' && link.startsWith('/catalog') && !/[?&]filter=/.test(link)) {
    return `${link}${link.includes('?') ? '&' : '?'}filter=review`
  }
  return link
}

/** Where a catalog import alert in the bell opens (CIXCI admins). */
export function importAlertTarget(eventType?: string): string {
  if (eventType === 'catalog.missing_device_reference') return '/catalog?tab=missing-devices'
  return '/catalog?tab=vendor-audit'
}
