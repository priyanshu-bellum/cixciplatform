/**
 * Shared formatting utilities used across pages.
 */

export const formatCurrency = (amount: number | string | null | undefined, currency: string = 'USD') => {
  if (amount === null || amount === undefined || amount === '') return '\u2014';
  let numericAmount: number;
  if (typeof amount === 'string') {
    const cleaned = amount.replace(/[^0-9.-]/g, '');
    numericAmount = parseFloat(cleaned);
  } else {
    numericAmount = amount;
  }
  if (isNaN(numericAmount)) return '\u2014';
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: currency || 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(numericAmount);
  } catch {
    return `${currency} ${numericAmount.toFixed(2)}`;
  }
};

export const formatDate = (dateStr: string | null | undefined) => {
  if (!dateStr) return '\u2014';
  // Handle date-only strings (YYYY-MM-DD) without timezone shift by parsing
  // components directly.  new Date("2026-10-02") interprets the value as UTC
  // midnight, but getDate() uses local time, causing off-by-one in US timezones.
  const dateOnlyMatch = dateStr.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (dateOnlyMatch) {
    const [, y, m, d] = dateOnlyMatch;
    return `${m}-${d}-${y}`;
  }
  const date = new Date(dateStr);
  if (isNaN(date.getTime())) return dateStr;
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const year = date.getFullYear();
  return `${month}-${day}-${year}`;
};

export const formatETDate = (dateString: string | null | undefined) => {
  if (!dateString) return '\u2014';
  try {
    const date = new Date(dateString);
    if (isNaN(date.getTime())) return '\u2014';
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }).formatToParts(date);
    const get = (t: string) => parts.find((p) => p.type === t)?.value ?? '';
    const mmddyyyy = `${get('month')}-${get('day')}-${get('year')}`;
    return `${mmddyyyy} ${get('hour')}:${get('minute')} ${get('dayPeriod')} ET`;
  } catch {
    return dateString;
  }
};

/** Widths the image proxy serves as smaller WebP copies (backend media/renditions.py). */
export type ImageWidth = 200 | 400 | 800

/** A CIXCI image (/api/img/<code>) at a display width; any other URL is returned unchanged. */
export const imageAtWidth = (url: string, width?: ImageWidth) =>
  width && /\/api\/img\/[A-Za-z0-9]+$/.test(url) ? `${url}?w=${width}` : url

export const getImageUrl = (path: string | null | undefined, width?: ImageWidth) => {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) return imageAtWidth(path, width);
  const apiBase = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000/api/v1';
  const host = apiBase.replace('/api/v1', '');
  return imageAtWidth(`${host}${path}`, width);
};
