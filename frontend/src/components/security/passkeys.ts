import { browserSupportsWebAuthn, startAuthentication, startRegistration } from '@simplewebauthn/browser'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'

/** Passkeys (BR-TEN-005): the server's options go to the browser and its signed answer comes back. */
export const passkeysSupported = () => browserSupportsWebAuthn()

export async function passkeySignIn(): Promise<{ access: string; refresh: string }> {
  const { data } = await api.post('/auth/passkey/options/', {})
  const credential = await startAuthentication({ optionsJSON: data.options })
  return (await api.post('/auth/passkey/verify/', { state: data.state, credential })).data
}

export async function addPasskey(name: string) {
  const { data } = await api.post('/auth/passkeys/register/options/', {})
  const credential = await startRegistration({ optionsJSON: data.options })
  return (await api.post('/auth/passkeys/register/', { state: data.state, credential, name })).data
}

/** A cancelled browser prompt reads as such, not as a failure. */
export function passkeyError(err: unknown, fallback: string) {
  const name = (err as { name?: string })?.name
  if (name === 'NotAllowedError' || name === 'AbortError') return 'The passkey prompt was closed or timed out.'
  if (name === 'InvalidStateError') return 'This device already has a passkey for your account.'
  return errorText(err, fallback)
}
