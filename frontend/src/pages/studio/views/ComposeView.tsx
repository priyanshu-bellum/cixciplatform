// Writing a post: images or one video, caption, where it goes, then approve and send. Nothing is sent
// without a person approving exactly what is shown here.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getImageUrl } from '../../../lib/formatters'
import { GOALS, NETWORK_LABEL, TONES, errorMessage, loadStudioFile, storeLink, studioApi } from '../api'
import type { CaptionDraft, Network, Post, StudioAsset, StudioStatus } from '../api'
import { Button, ConfirmButton, Field, Icon, Modal, PlayMark, Segmented, StatusTag, VideoPlayer, useToast, when } from '../ui'

const EDITABLE = ['draft', 'review_required', 'approved', 'scheduled']
const DELETABLE = ['draft', 'review_required', 'cancelled']
const LIMITS: Record<Network, number> = { instagram: 2200, facebook: 2200, linkedin: 2200 }
// One-click changes to the caption that is there (AI only; the server keeps the same fact checks).
const CHANGES: { key: string; label: string; hint: string }[] = [
  { key: 'shorter', label: 'Shorter', hint: 'Say the same in fewer words' },
  { key: 'longer', label: 'Longer', hint: 'Add a sentence or two from the product record' },
  { key: 'punchier', label: 'Punchier', hint: 'A stronger first line' },
  { key: 'emoji', label: 'Add emojis', hint: 'A few fitting emojis' },
  { key: 'plain', label: 'Plain', hint: 'No emojis or exclamation marks' },
  { key: 'fix', label: 'Fix spelling', hint: 'Spelling and grammar only' },
]

interface Form { caption: string; link: string; networks: Network[]; show_price: boolean; goal: string; asset_ids: string[] }
const formOf = (post: Post): Form => ({ caption: post.caption, link: post.link, networks: post.networks, show_price: post.show_price, goal: post.goal, asset_ids: post.asset_ids })
const same = (a: Form, b: Form) => JSON.stringify(a) === JSON.stringify(b)

const localInput = (date: Date) => {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function Preview({ network, name, assets, caption, link }: { network: Network; name: string; assets: StudioAsset[]; caption: string; link: string }) {
  const [index, setIndex] = useState(0)
  const shown = assets[Math.min(index, Math.max(0, assets.length - 1))]
  const text = (
    <div className="st-pv-text">
      {network === 'instagram' && <b>{name || 'yourstore'} </b>}
      {caption || <span className="st-muted">Your caption appears here.</span>}
      {link && <span className="st-pv-link">{link}</span>}
    </div>
  )
  const media = (
    <div className="st-pv-media">
      {shown ? (shown.is_video ? <VideoPlayer asset={shown} /> : <img src={getImageUrl(shown.url, 800)} alt="" />) : <span className="st-muted">No image yet</span>}
      {assets.length > 1 && (
        <div className="st-pv-dots">
          {assets.map((asset, at) => <button key={asset.id} type="button" className={at === index ? 'is-on' : ''} onClick={() => setIndex(at)} aria-label={`Image ${at + 1}`} />)}
        </div>
      )}
    </div>
  )
  return (
    <div className={`st-pv is-${network}`}>
      <div className="st-pv-head"><i aria-hidden="true">{(name || 'S').charAt(0).toUpperCase()}</i><span>{name || 'Your store'}<small>{NETWORK_LABEL[network]} preview</small></span></div>
      {network === 'instagram' ? <>{media}{text}</> : <>{text}{media}</>}
    </div>
  )
}

export default function ComposeView({ status }: { status: StudioStatus }) {
  const { postId } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const can = status.can
  const creating = useRef(false)

  // A new post is saved as a draft at once, so nothing typed here can be lost.
  useEffect(() => {
    if (postId || creating.current || !can?.create) return
    creating.current = true
    const assets = (params.get('assets') ?? '').split(',').filter(Boolean)
    const products = (params.get('products') ?? '').split(',').filter(Boolean)
    studioApi.createPost({ asset_ids: assets, product_ids: products, networks: [] })
      .then(post => navigate(`/studio/compose/${post.id}`, { replace: true }))
      .catch(error => { toast(errorMessage(error, 'The post could not be started.'), 'bad'); navigate('/studio/posts', { replace: true }) })
  }, [postId, params, navigate, toast, can])

  const { data: post } = useQuery({
    queryKey: ['studio', 'post', postId], queryFn: () => studioApi.post(postId as string), enabled: !!postId,
    refetchInterval: query => (query.state.data?.status === 'processing' || query.state.data?.status === 'scheduled' ? 8000 : false),
  })
  const { data: brand } = useQuery({ queryKey: ['studio', 'brand'], queryFn: studioApi.brand })
  const { data: connections } = useQuery({ queryKey: ['studio', 'connections'], queryFn: studioApi.connections })
  const { data: library } = useQuery({ queryKey: ['studio', 'assets'], queryFn: () => studioApi.assets() })
  const productIds = post?.product_ids.join(',') ?? ''
  const { data: productData } = useQuery({
    queryKey: ['studio', 'products', 'ids', productIds], queryFn: () => studioApi.products({ ids: productIds }), enabled: !!productIds,
  })
  const products = productData?.results ?? []

  const [form, setForm] = useState<Form | null>(null)
  const [busy, setBusy] = useState('')
  const [picker, setPicker] = useState(false)
  const [network, setNetwork] = useState<Network>('instagram')
  const [draft, setDraft] = useState<CaptionDraft | null>(null)
  const [tone, setTone] = useState('')
  const [note, setNote] = useState('')
  const [offer, setOffer] = useState('')
  const [whenLocal, setWhenLocal] = useState(() => localInput(new Date(Date.now() + 60 * 60 * 1000)))
  const [earliest] = useState(() => localInput(new Date(Date.now() + 5 * 60 * 1000)))
  const loadedVersion = useRef<string>('')

  // Take the saved post into the form when it first loads or changes on the server.
  useEffect(() => {
    if (!post) return
    const stamp = `${post.id}:${post.version}:${post.status}`
    if (loadedVersion.current === stamp) return
    loadedVersion.current = stamp
    setForm(formOf(post))
  }, [post])

  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm(current => current ? { ...current, [key]: value } : current)
  const editable = !!post && EDITABLE.includes(post.status) && !!can?.create
  const dirty = !!post && !!form && !same(form, formOf(post))
  const assets = useMemo(() => {
    const known = new Map<string, StudioAsset>([...(library ?? []), ...(post?.assets ?? [])].map(asset => [asset.id, asset]))
    return (form?.asset_ids ?? []).flatMap(id => known.get(id) ?? [])
  }, [form?.asset_ids, library, post?.assets])
  const connected = useMemo(() => new Set((connections?.networks ?? []).filter(item => item.state === 'connected').map(item => item.network)), [connections])

  const refresh = useCallback((saved: Post) => {
    queryClient.setQueryData(['studio', 'post', saved.id], (current: Post | undefined) => ({ ...current, ...saved }))
    void queryClient.invalidateQueries({ queryKey: ['studio', 'posts'] })
    void queryClient.invalidateQueries({ queryKey: ['studio', 'post', saved.id] })
  }, [queryClient])

  const run = async (label: string, work: () => Promise<Post>, done?: string) => {
    setBusy(label)
    try {
      const saved = await work()
      refresh(saved)
      if (done) toast(done, 'good')
      return saved
    } catch (error) {
      toast(errorMessage(error), 'bad')
      return null
    } finally {
      setBusy('')
    }
  }

  const persist = async () => (post && form && dirty ? run('save', () => studioApi.updatePost(post.id, form)) : post ?? null)

  const act = async (name: string, body: object, done: string) => {
    const saved = await persist()
    if (!saved) return
    await run(name, () => studioApi.postAction(saved.id, name, body), done)
  }

  // Removing a post never waits on the unsaved edits in the form: they go with it.
  const cancelPost = async () => {
    if (post) await run('cancel', () => studioApi.postAction(post.id, 'cancel'), 'Post cancelled')
  }
  const deletePost = async () => {
    if (!post) return
    setBusy('delete')
    try {
      await studioApi.deletePost(post.id)
      queryClient.removeQueries({ queryKey: ['studio', 'post', post.id] })
      await queryClient.invalidateQueries({ queryKey: ['studio', 'posts'] })
      toast('Post deleted', 'good')
      navigate('/studio/posts', { replace: true })
    } catch (error) {
      toast(errorMessage(error, 'The post could not be deleted.'), 'bad')
      setBusy('')
    }
  }

  const draftCaptions = async () => {
    if (!post || !form) return
    setBusy('draft')
    try {
      setDraft(await studioApi.captions({
        post_id: post.id, product_ids: post.product_ids, goal: form.goal, tone: tone || brand?.tone, network,
        show_price: form.show_price, note, offer_text: offer,
      }))
    } catch (error) {
      toast(errorMessage(error, 'Drafts could not be made.'), 'bad')
    } finally {
      setBusy('')
    }
  }

  // Writing help lives on the caption box. The spark writes a caption (what is typed there is
  // taken as what to mention) and, pressed again, shows the next version; the chips change the
  // caption that is there. The text before the help is kept, so any of it can be taken back.
  const [assist, setAssist] = useState<{ kind: 'write' | 'change'; before: string; options: string[]; warnings: string[][]; at: number } | null>(null)
  const show = (kind: 'write' | 'change', before: string, made: CaptionDraft, tail = '') => {
    const options = made.variants.map(variant => kind === 'change' ? variant.caption + tail
      : variant.caption + (variant.hashtags.length ? `\n\n${variant.hashtags.map(tag => `#${tag}`).join(' ')}` : ''))
    setAssist({ kind, before, options, warnings: made.variants.map(variant => variant.warnings), at: 0 })
    set('caption', options[0])
  }
  const captionBody = () => ({
    post_id: post?.id, product_ids: post?.product_ids, goal: form?.goal, tone: tone || brand?.tone, network,
    show_price: form?.show_price, offer_text: offer,
  })

  const writeCaption = async () => {
    if (!post || !form) return
    // More versions are already here: show the next one without asking again.
    if (assist?.kind === 'write' && assist.at < assist.options.length - 1) {
      setAssist({ ...assist, at: assist.at + 1 })
      return set('caption', assist.options[assist.at + 1])
    }
    const before = assist?.kind === 'write' ? assist.before : form.caption
    setBusy('write')
    try {
      const made = await studioApi.captions({ ...captionBody(), note: (before.trim() || note).slice(0, 300) })
      if (!made.variants.length) return toast(made.notice || 'No caption could be written for this product.', 'bad')
      setDraft(made)
      show('write', before, made)
      if (!assist) toast(made.source === 'ai' ? 'AI wrote the caption. Read it before approving.' : 'Caption written from the product record. Read it before approving.', 'info')
    } catch (error) {
      toast(errorMessage(error, 'The caption could not be written.'), 'bad')
    } finally {
      setBusy('')
    }
  }

  const changeCaption = async (change: string) => {
    if (!post || !form || !form.caption.trim()) return
    const before = form.caption
    // Hashtags at the end stay as they are; only the words above them are changed.
    const tail = /\n\n(?:#\w+[ \t]*)+$/.exec(before)?.[0] ?? ''
    setBusy(`change:${change}`)
    try {
      const made = await studioApi.captions({ ...captionBody(), note, rewrite: change, current_caption: before.slice(0, before.length - tail.length) })
      if (!made.variants.length) return toast(made.notice || 'The caption could not be changed just now.', 'bad')
      show('change', assist?.kind === 'change' ? assist.before : before, made, tail)
    } catch (error) {
      toast(errorMessage(error, 'The caption could not be changed.'), 'bad')
    } finally {
      setBusy('')
    }
  }

  const copyCaption = async () => {
    if (!form) return
    try {
      await navigator.clipboard.writeText(form.caption + (form.link ? `\n\n${form.link}` : ''))
      toast('Caption copied', 'good')
    } catch {
      toast('Copying is blocked in this browser. Select the text and copy it.', 'bad')
    }
  }

  const download = async () => {
    for (const asset of assets) {
      try {
        const link = document.createElement('a')
        if (asset.is_video) {
          link.href = await loadStudioFile(asset.media_asset)
          link.download = `${(asset.name || 'post-video').replace(/[^\w-]+/g, '-')}.mp4`
          link.click()
          continue
        }
        const blob = await fetch(getImageUrl(asset.url)).then(response => response.blob())
        link.href = URL.createObjectURL(blob)
        link.download = `${(asset.name || 'post-image').replace(/[^\w-]+/g, '-')}.jpg`
        link.click()
        window.setTimeout(() => URL.revokeObjectURL(link.href), 4000)
      } catch {
        window.open(getImageUrl(asset.url), '_blank', 'noopener')
      }
    }
  }

  if (!can?.create && !postId) return <div className="st-page"><p className="st-note">Writing posts needs the "Create posts and images" permission.</p></div>
  if (!post || !form) return <div className="st-loading" aria-label="Loading the post" />

  const lead = products[0]
  const suggested = lead && brand?.storefront_url_template ? storeLink(brand.storefront_url_template, lead.sku) : ''
  const problems = [
    ...(!form.caption.trim() ? ['Write a caption.'] : []),
    ...(form.asset_ids.length === 0 ? ['Add an image or a video.'] : []),
    ...(form.networks.length === 0 ? ['Choose where it goes.'] : []),
    ...(post.problems ?? []).filter(text => !/caption|image or a video\.|account/i.test(text)),
  ]
  // A video goes out on its own; images go together.
  const pick = (asset: StudioAsset) => {
    const ids = form.asset_ids
    if (ids.includes(asset.id)) return set('asset_ids', ids.filter(id => id !== asset.id))
    if (asset.is_video) return set('asset_ids', [asset.id])
    const stills = ids.filter(id => !assets.some(item => item.id === id && item.is_video))
    if (stills.length < 10) set('asset_ids', [...stills, asset.id])
  }
  const hasVideo = assets.some(asset => asset.is_video)
  const canHelp = editable && post.product_ids.length > 0
  const aiOn = !!brand?.ai_assist && !!status.ai_available
  const helping = busy === 'write' || busy.startsWith('change:')
  const waiting = post.status === 'draft' || post.status === 'review_required'
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone

  return (
    <div className="st-compose">
      <div className="st-compose-head">
        <Link to="/studio/posts" className="st-back">All posts</Link>
        <StatusTag status={post.status} />
        {post.approved && post.approved_by && <span className="st-muted">Approved by {post.approved_by}, {when(post.approved_at)}</span>}
        {dirty && <span className="st-unsaved">Unsaved changes</span>}
        <span className="st-editor-space" />
        {editable && <Button small busy={busy === 'save'} disabled={!dirty} onClick={() => void persist().then(saved => saved && toast('Draft saved', 'good'))}>Save draft</Button>}
      </div>

      {post.hold_reason && !['published'].includes(post.status) && <p className="st-alert">{post.hold_reason}</p>}
      {editable && (post.status === 'approved' || post.status === 'scheduled') && dirty && (
        <p className="st-alert is-soft">You changed an approved post. Saving it puts it back to draft, and it needs approval again.</p>
      )}

      <div className="st-compose-grid">
        <section className="st-compose-write">
          <div className="st-compose-images">
            {assets.map(asset => (
              <figure key={asset.id}>
                <div className="st-thumb"><img src={getImageUrl(asset.url, 400)} alt={asset.name} /><PlayMark asset={asset} /></div>
                {editable && (
                  <figcaption>
                    {asset.has_design && <Link to={`/studio/editor?asset=${asset.id}`}>{asset.is_video ? 'Design' : 'Edit'}</Link>}
                    <button type="button" onClick={() => set('asset_ids', form.asset_ids.filter(id => id !== asset.id))}>Remove</button>
                  </figcaption>
                )}
              </figure>
            ))}
            {editable && form.asset_ids.length < 10 && <button type="button" className="st-add-image" onClick={() => setPicker(true)}>{hasVideo ? 'Change it' : 'Add an image or a video'}</button>}
          </div>
          {products.length > 0 && <p className="st-muted">About {products.map(product => product.name).join(', ')}</p>}

          <div className="st-caption-box">
            <Field label="Caption" hint={`${form.caption.length} of ${LIMITS[network]} characters`}>
              <textarea className="st-textarea st-caption" rows={7} value={form.caption} maxLength={2200} readOnly={!editable || helping}
                onChange={event => { set('caption', event.target.value); setAssist(null) }}
                placeholder={canHelp ? 'Say what it is and who it is for. Or type a few words, like "gift idea, new color", and press the spark.' : 'Say what it is and who it is for.'} />
            </Field>
            {canHelp && (
              <div className="st-caption-tools">
                {assist && !helping && (
                  <button type="button" className="st-caption-undo" onClick={() => { set('caption', assist.before); setAssist(null) }}>
                    {assist.kind === 'change' ? 'Undo the change' : assist.before.trim() ? 'Put back what I wrote' : 'Clear it'}
                  </button>
                )}
                <button type="button" className={`st-spark${busy === 'write' ? ' is-busy' : ''}`} onClick={() => void writeCaption()} disabled={helping}
                  title={assist?.kind === 'write' ? 'Show another version' : form.caption.trim() ? 'Write the caption from what you typed' : 'Write the caption for me'}>
                  <Icon name="spark" size={17} />
                  <span>{busy === 'write' ? 'Writing' : assist?.kind === 'write' ? `Try another (${assist.at + 1} of ${assist.options.length})` : form.caption.trim() ? 'Write from this' : 'Write it for me'}</span>
                </button>
              </div>
            )}
            {canHelp && aiOn && form.caption.trim() && (
              <div className="st-caption-changes" role="group" aria-label="Change the caption">
                {CHANGES.map(item => (
                  <button key={item.key} type="button" className={`st-chip${busy === `change:${item.key}` ? ' is-busy' : ''}`} disabled={helping}
                    onClick={() => void changeCaption(item.key)} title={item.hint}>{busy === `change:${item.key}` ? 'Working' : item.label}</button>
                ))}
              </div>
            )}
            {assist && (assist.warnings[assist.at] ?? []).length > 0 && (
              <ul className="st-problems">{assist.warnings[assist.at].map(warning => <li key={warning}>{warning}</li>)}</ul>
            )}
          </div>

          {editable && post.product_ids.length > 0 && (
            <div className="st-drafter">
              <div className="st-drafter-head">
                <h3>Need a first draft?</h3>
                <p className="st-muted">
                  {brand?.ai_assist && status.ai_available ? 'AI drafts use only the product record and your brand profile. You decide what gets posted.'
                    : status.ai_available ? <>Drafts are built from the product record. For AI drafts, turn on AI assistance in <Link to="/studio/brand">Brand</Link>.</>
                      : 'Drafts are built from the product record.'}
                </p>
              </div>
              <div className="st-drafter-row">
                <Field label="Goal">
                  <select className="st-select" value={form.goal} onChange={event => set('goal', event.target.value)}>
                    {GOALS.map(goal => <option key={goal.value} value={goal.value}>{goal.label}</option>)}
                  </select>
                </Field>
                <Field label="Tone">
                  <select className="st-select" value={tone || brand?.tone || 'friendly'} onChange={event => setTone(event.target.value)}>
                    {TONES.map(item => <option key={item} value={item}>{item.charAt(0).toUpperCase() + item.slice(1)}</option>)}
                  </select>
                </Field>
              </div>
              {form.goal === 'buyer_offer' && (
                <Field label="Your offer, in your words" hint="It is used as written. CIXCI does not check or invent offers.">
                  <input className="st-input" value={offer} onChange={event => setOffer(event.target.value)} maxLength={300} placeholder="Free screen protector with every case this week" />
                </Field>
              )}
              <Field label="Anything to mention? (optional)">
                <input className="st-input" value={note} onChange={event => setNote(event.target.value)} maxLength={300} placeholder="Back to school, gift idea, new color" />
              </Field>
              <label className="st-check">
                <input type="checkbox" checked={form.show_price} onChange={event => set('show_price', event.target.checked)} disabled={!lead?.msrp} />
                <span>{lead?.msrp ? `Mention the MSRP ($${lead.msrp})` : 'No MSRP on record for this product'}</span>
              </label>
              <Button busy={busy === 'draft'} onClick={draftCaptions}>{draft ? 'Draft again' : 'Draft captions'}</Button>
              {draft?.notice && <p className="st-note">{draft.notice}</p>}
              {draft && (
                <div className="st-variants">
                  {draft.variants.map((variant, index) => (
                    <article key={index}>
                      <p>{variant.caption}</p>
                      {variant.hashtags.length > 0 && <p className="st-variant-tags">{variant.hashtags.map(tag => `#${tag}`).join(' ')}</p>}
                      {variant.warnings.map(warning => <p key={warning} className="st-variant-warn">{warning}</p>)}
                      <Button small onClick={() => {
                        set('caption', variant.caption + (variant.hashtags.length ? `\n\n${variant.hashtags.map(tag => `#${tag}`).join(' ')}` : ''))
                        toast(draft.source === 'ai' ? 'AI draft placed in the caption. Read it before approving.' : 'Draft placed in the caption', 'info')
                      }}>Use this</Button>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          <Field label="Link (optional)" hint={suggested && form.link !== suggested && editable ? undefined : 'Shown under the caption. Must start with https://'}>
            <input className="st-input" value={form.link} readOnly={!editable} onChange={event => set('link', event.target.value)} placeholder="https://yourstore.com/product" inputMode="url" />
          </Field>
          {editable && suggested && form.link !== suggested && (
            <button type="button" className="st-chip" onClick={() => set('link', suggested)}>Use your store link: {suggested}</button>
          )}
        </section>

        <aside className="st-compose-side">
          <Segmented label="Preview for" value={network} onChange={setNetwork}
            options={(status.networks ?? []).map(item => ({ value: item, label: NETWORK_LABEL[item] }))} />
          <Preview network={network} name={brand?.brand_name ?? ''} assets={assets} caption={form.caption} link={form.link} />

          <div className="st-where">
            <h3>Where it goes</h3>
            {(status.networks ?? []).map(item => (
              <label key={item} className="st-check">
                <input type="checkbox" checked={form.networks.includes(item)} disabled={!editable}
                  onChange={event => set('networks', event.target.checked ? [...form.networks, item].sort() as Network[] : form.networks.filter(value => value !== item))} />
                <span>{NETWORK_LABEL[item]}{!connected.has(item) && <em> not connected</em>}</span>
              </label>
            ))}
            {(status.networks ?? []).some(item => !connected.has(item)) && <Link to="/studio/accounts" className="st-link">Connect accounts</Link>}
          </div>

          <div className="st-actions">
            {waiting && (
              <>
                {problems.length > 0 && <ul className="st-problems">{problems.map(text => <li key={text}>{text}</li>)}</ul>}
                {can?.approve
                  ? <Button tone="primary" busy={busy === 'approve'} disabled={problems.length > 0} onClick={() => act('approve', {}, 'Approved')}>Approve this post</Button>
                  : <p className="st-note">Someone with the "Approve posts" permission has to approve this before it can go out.</p>}
              </>
            )}
            {post.status === 'approved' && !dirty && (
              can?.publish ? (
                <>
                  <Button tone="primary" busy={busy === 'schedule'} onClick={() => act('schedule', { now: true }, 'Sent for publishing')}>Publish now</Button>
                  <Field label="Or pick a time" hint={`Your time zone: ${zone}`}>
                    <input className="st-input" type="datetime-local" value={whenLocal} min={earliest} onChange={event => setWhenLocal(event.target.value)} />
                  </Field>
                  <Button busy={busy === 'schedule'} disabled={!whenLocal} onClick={() => act('schedule', { scheduled_at: new Date(whenLocal).toISOString(), timezone: zone }, 'Scheduled')}>Schedule</Button>
                  {!status.publishing_configured && <p className="st-note">Publishing from CIXCI is not switched on yet. Until then, download the {hasVideo ? 'video' : 'images'} and copy the caption to post it yourself.</p>}
                </>
              ) : <p className="st-note">Approved. Someone with the "Publish and schedule posts" permission can send it.</p>
            )}
            {post.status === 'scheduled' && (
              <>
                <p className="st-scheduled">Goes out {when(post.scheduled_at)}</p>
                {can?.publish && <Button busy={busy === 'unschedule'} onClick={() => act('unschedule', {}, 'Taken off the schedule')}>Take off the schedule</Button>}
              </>
            )}
            {post.status === 'processing' && <p className="st-note">Sending to your accounts. This page updates by itself.</p>}
            {post.status === 'status_unknown' && can?.publish && (
              <>
                <p className="st-note">Check your accounts: is this post there?</p>
                <div className="st-row">
                  <Button busy={busy === 'resolve'} onClick={() => act('resolve', { published: true }, 'Marked as published')}>Yes, it is posted</Button>
                  <Button busy={busy === 'resolve'} onClick={() => act('resolve', { published: false }, 'Marked as not published')}>No, it is not</Button>
                </div>
              </>
            )}
            {post.results.length > 0 && (
              <ul className="st-results">
                {post.results.map(result => (
                  <li key={result.network} className={`is-${result.status}`}>
                    <b>{NETWORK_LABEL[result.network]}</b>
                    {result.status === 'published' ? (result.post_url ? <a href={result.post_url} target="_blank" rel="noopener noreferrer">View the post</a> : 'Published')
                      : result.status === 'pending' ? 'Waiting for confirmation' : (result.error_message || 'Not published')}
                  </li>
                ))}
              </ul>
            )}
            {(post.status === 'failed' || post.status === 'partially_published') && can?.publish && (
              <Button busy={busy === 'retry'} onClick={() => act('retry', {}, 'Sending again')}>Send again to the accounts that failed</Button>
            )}
            <div className="st-row st-actions-more">
              <Button small tone="quiet" onClick={copyCaption}>Copy caption</Button>
              <Button small tone="quiet" onClick={download} disabled={assets.length === 0}>{hasVideo ? 'Download video' : 'Download images'}</Button>
              {can?.create && <Button small tone="quiet" busy={busy === 'duplicate'} onClick={async () => {
                const copy = await run('duplicate', () => studioApi.postAction(post.id, 'duplicate'), 'Copy made')
                if (copy) navigate(`/studio/compose/${copy.id}`)
              }}>Duplicate</Button>}
              {/* A draft or a cancelled post is deleted for good; an approved or scheduled one is cancelled and kept. */}
              {can?.create && DELETABLE.includes(post.status)
                ? <ConfirmButton small busy={busy === 'delete'} confirm="Yes, delete it" onConfirm={() => void deletePost()}>{post.status === 'cancelled' ? 'Delete post' : 'Delete draft'}</ConfirmButton>
                : editable && <ConfirmButton small busy={busy === 'cancel'} confirm="Yes, cancel it" onConfirm={() => void cancelPost()}>Cancel post</ConfirmButton>}
            </div>
          </div>
        </aside>
      </div>

      {picker && (
        <Modal title="Add an image or a video" wide onClose={() => setPicker(false)}
          actions={<><Link className="st-btn is-plain" to="/studio">Make a new image</Link><Button tone="primary" onClick={() => setPicker(false)}>Done</Button></>}>
          {(library ?? []).filter(asset => asset.kind !== 'logo').length === 0 && <p className="st-muted">You have no images yet. Make one from a product on the Create page.</p>}
          <p className="st-muted">A post carries up to ten images, or one video on its own.</p>
          <div className="st-pick-grid">
            {(library ?? []).filter(asset => asset.kind !== 'logo').map(asset => {
              const on = form.asset_ids.includes(asset.id)
              return (
                <button key={asset.id} type="button" className={on ? 'is-on' : ''} aria-pressed={on}
                  onClick={() => pick(asset)}>
                  <div className="st-thumb"><img src={getImageUrl(asset.url, 400)} alt={asset.name} loading="lazy" /><PlayMark asset={asset} /></div>
                  <span>{asset.name || 'Untitled'}</span>
                </button>
              )
            })}
          </div>
        </Modal>
      )}
    </div>
  )
}
