// Error reporting to the self-hosted GlitchTip (errors.cixci.com). GlitchTip speaks the
// Sentry protocol, so the Sentry SDK is the client. Off unless VITE_GLITCHTIP_DSN was
// set when the app was built, which keeps local development silent.
//
// Errors only: no performance tracing, no session tracking (GlitchTip has none), no
// session replay. What is sent is the error, its stack trace, the page path and the
// environment name; no user identity, cookies, query strings or console output.
import * as Sentry from '@sentry/react'
import type { RootOptions } from 'react-dom/client'

const dsn: string = import.meta.env.VITE_GLITCHTIP_DSN || ''
const FILTERED = '[Filtered]'
const API_KEY = /cixci_key_[0-9a-fA-F]+/g
const BEARER = /\b(bearer|api-key)\s+[A-Za-z0-9._~+/=-]{8,}/gi

export const errorReportingEnabled = dsn !== ''

/** Mask credentials that can appear inside a message. */
export function scrubText(value: string): string {
  return value.replace(API_KEY, `cixci_key_${FILTERED}`).replace(BEARER, (_match, scheme: string) => `${scheme} ${FILTERED}`)
}

/** An address without its query string and fragment: search terms and tokens stay in the browser. */
export function withoutQuery(url: string): string {
  return url.split(/[?#]/)[0]
}

export function scrubEvent<T extends Sentry.ErrorEvent>(event: T): T {
  delete event.user
  if (event.request) {
    delete event.request.cookies
    delete event.request.data
    delete event.request.query_string
    if (event.request.url) event.request.url = withoutQuery(event.request.url)
    if (event.request.headers) {
      // Only what describes the browser; never Authorization or cookies.
      const { 'User-Agent': userAgent } = event.request.headers
      event.request.headers = userAgent ? { 'User-Agent': userAgent } : {}
    }
  }
  if (event.message) event.message = scrubText(event.message)
  for (const entry of event.exception?.values ?? []) {
    if (entry.value) entry.value = scrubText(entry.value)
  }
  return event
}

export function scrubBreadcrumb(crumb: Sentry.Breadcrumb): Sentry.Breadcrumb | null {
  // Console output can hold anything a screen logged; it is not sent.
  if (crumb.category === 'console') return null
  if (crumb.category === 'fetch' || crumb.category === 'xhr') {
    const { method, status_code: status, url } = crumb.data ?? {}
    crumb.data = { method, status_code: status, url: typeof url === 'string' ? withoutQuery(url) : undefined }
  } else if (crumb.category === 'navigation') {
    const { from, to } = crumb.data ?? {}
    crumb.data = { from: typeof from === 'string' ? withoutQuery(from) : undefined, to: typeof to === 'string' ? withoutQuery(to) : undefined }
  }
  if (crumb.message) crumb.message = scrubText(crumb.message)
  return crumb
}

export function initErrorReporting(): void {
  if (!errorReportingEnabled) return
  Sentry.init({
    dsn,
    environment: import.meta.env.VITE_GLITCHTIP_ENVIRONMENT || 'unknown',
    // Nothing about the user or the requests is collected automatically.
    dataCollection: { userInfo: false, cookies: false, httpHeaders: false, httpBodies: [], urlQueryParams: false },
    tracesSampleRate: 0,
    // GlitchTip does not support sessions.
    integrations: defaults => defaults.filter(integration => integration.name !== 'BrowserSession'),
    beforeSend: scrubEvent,
    beforeBreadcrumb: scrubBreadcrumb,
  })
}

/** React reports render errors here, including those an ErrorBoundary catches and shows. */
export function rootErrorHandlers(): RootOptions | undefined {
  if (!errorReportingEnabled) return undefined
  const report = Sentry.reactErrorHandler()
  return { onUncaughtError: report, onCaughtError: report, onRecoverableError: report }
}
