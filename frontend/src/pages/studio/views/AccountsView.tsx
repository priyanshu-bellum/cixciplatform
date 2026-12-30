// Social accounts of the company. Signing in happens on the publishing service's own page, in a
// new tab; the studio then asks the service which accounts are really linked.
import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { NETWORK_LABEL, errorMessage, studioApi } from '../api'
import type { Connections, StudioStatus } from '../api'
import { Button, useToast, when } from '../ui'

const STATE: Record<string, { label: string; tone: string }> = {
  connected: { label: 'Connected', tone: 'good' },
  reconnect_required: { label: 'Reconnect needed', tone: 'warn' },
  disconnected: { label: 'Not connected', tone: 'quiet' },
  restricted: { label: 'Restricted', tone: 'bad' },
}

export default function AccountsView({ status }: { status: StudioStatus }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { data } = useQuery({ queryKey: ['studio', 'connections'], queryFn: studioApi.connections })
  const [busy, setBusy] = useState('')
  const [linking, setLinking] = useState(false)
  const canConnect = !!status.can?.connect

  const put = (next: Connections) => queryClient.setQueryData(['studio', 'connections'], next)

  const refresh = async (quiet = false) => {
    if (!quiet) setBusy('refresh')
    try {
      put(await studioApi.refreshConnections())
    } catch (error) {
      if (!quiet) toast(errorMessage(error), 'bad')
    } finally {
      if (!quiet) setBusy('')
    }
  }

  // Coming back from the sign-in tab: ask the service what is linked now.
  useEffect(() => {
    if (!linking) return
    const check = () => { if (document.visibilityState === 'visible') void refresh(true) }
    document.addEventListener('visibilitychange', check)
    window.addEventListener('focus', check)
    return () => { document.removeEventListener('visibilitychange', check); window.removeEventListener('focus', check) }
  }, [linking]) // eslint-disable-line react-hooks/exhaustive-deps

  const connect = async () => {
    // Opened before the request so the browser does not treat it as a pop-up.
    const tab = window.open('', '_blank')
    setBusy('link')
    try {
      const session = await studioApi.link()
      if (tab) { tab.opener = null; tab.location.href = session.url } else window.location.href = session.url
      setLinking(true)
    } catch (error) {
      tab?.close()
      toast(errorMessage(error), 'bad')
    } finally {
      setBusy('')
    }
  }

  const disconnect = async (network: string) => {
    setBusy(network)
    try {
      put(await studioApi.disconnect(network))
      toast('Account disconnected', 'good')
    } catch (error) {
      toast(errorMessage(error), 'bad')
    } finally {
      setBusy('')
    }
  }

  if (!data) return <div className="st-loading" aria-label="Loading" />
  return (
    <div className="st-page is-narrow">
      <div className="st-page-head">
        <div>
          <h1 className="st-h1">Accounts</h1>
          <p className="st-sub">Where your posts go. The whole team posts through these accounts.</p>
        </div>
        {data.configured && canConnect && <Button tone="primary" busy={busy === 'link'} onClick={connect}>Connect an account</Button>}
      </div>
      {!data.configured && (
        <p className="st-alert is-soft">
          Publishing from CIXCI is not switched on yet. You can make images, write posts and get them approved now,
          then download them and post by hand. Accounts can be connected here as soon as CIXCI turns publishing on.
        </p>
      )}
      {data.configured && !canConnect && <p className="st-note">Connecting accounts needs the "Manage social accounts" permission.</p>}
      {linking && <p className="st-note">Sign in on the page that opened, then come back here. This list updates when you return.</p>}
      <ul className="st-accounts">
        {data.networks.map(item => {
          const state = STATE[item.state] ?? STATE.disconnected
          return (
            <li key={item.network}>
              <div>
                <h2>{NETWORK_LABEL[item.network]}</h2>
                <p>{item.display_name || (item.state === 'connected' ? 'Account linked' : 'No account linked')}
                  {item.verified_at && item.state === 'connected' ? `, checked ${when(item.verified_at)}` : ''}</p>
              </div>
              <span className={`st-tag is-${state.tone}`}>{state.label}</span>
              {data.configured && canConnect && item.state === 'connected' && (
                <Button small tone="quiet" busy={busy === item.network} onClick={() => void disconnect(item.network)}>Disconnect</Button>
              )}
              {data.configured && canConnect && item.state === 'reconnect_required' && <Button small busy={busy === 'link'} onClick={connect}>Reconnect</Button>}
            </li>
          )
        })}
      </ul>
      {data.configured && <Button small tone="quiet" busy={busy === 'refresh'} onClick={() => void refresh()}>Check again</Button>}
    </div>
  )
}
