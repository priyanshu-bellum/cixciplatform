// The company's brand profile: how posts sound, the store link and the logo.
import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getImageUrl } from '../../../lib/formatters'
import { TONES, errorMessage, studioApi } from '../api'
import type { Brand, StudioStatus } from '../api'
import { Button, Field, useToast } from '../ui'

const list = (text: string) => text.split(',').map(item => item.trim()).filter(Boolean)

export default function BrandView({ status }: { status: StudioStatus }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const file = useRef<HTMLInputElement>(null)
  const { data: brand } = useQuery({ queryKey: ['studio', 'brand'], queryFn: studioApi.brand })
  const { data: logos } = useQuery({ queryKey: ['studio', 'assets', 'logo'], queryFn: () => studioApi.assets('logo') })
  const [form, setForm] = useState<Brand | null>(null)
  const [avoid, setAvoid] = useState('')
  const [tags, setTags] = useState('')
  const [busy, setBusy] = useState('')
  const loaded = useRef(0)
  const canEdit = !!status.can?.brand

  useEffect(() => {
    if (!brand || loaded.current === brand.version) return
    loaded.current = brand.version
    setForm(brand)
    setAvoid(brand.avoid_words.join(', '))
    setTags(brand.hashtags.join(', '))
  }, [brand])

  if (!form) return <div className="st-loading" aria-label="Loading" />
  const set = <K extends keyof Brand>(key: K, value: Brand[K]) => setForm(current => current ? { ...current, [key]: value } : current)
  const logo = logos?.find(asset => asset.id === form.logo_asset)

  const save = async (patch: Partial<Brand> = {}) => {
    setBusy('save')
    try {
      const saved = await studioApi.saveBrand({
        brand_name: form.brand_name, tone: form.tone, voice_notes: form.voice_notes, avoid_words: list(avoid), hashtags: list(tags),
        storefront_url_template: form.storefront_url_template, brand_color: form.brand_color, timezone: form.timezone,
        ai_assist: form.ai_assist, logo_asset: form.logo_asset, ...patch,
      })
      queryClient.setQueryData(['studio', 'brand'], saved)
      toast('Brand profile saved', 'good')
    } catch (error) {
      toast(errorMessage(error, 'The brand profile could not be saved.'), 'bad')
    } finally {
      setBusy('')
    }
  }

  const uploadLogo = async (picked: File) => {
    setBusy('logo')
    try {
      const body = new FormData()
      body.append('file', picked)
      body.append('kind', 'logo')
      body.append('name', 'Logo')
      const asset = await studioApi.saveAsset(body)
      await queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      set('logo_asset', asset.id)
      await save({ logo_asset: asset.id })
    } catch (error) {
      toast(errorMessage(error, 'The logo could not be uploaded.'), 'bad')
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="st-page is-narrow">
      <div className="st-page-head">
        <div>
          <h1 className="st-h1">Brand</h1>
          <p className="st-sub">How your posts should sound and look. Drafts and looks follow this.</p>
        </div>
        {canEdit && <Button tone="primary" busy={busy === 'save'} onClick={() => void save()}>Save brand profile</Button>}
      </div>
      {!canEdit && <p className="st-note">You can read this. Changing it needs the "Edit the brand profile" permission.</p>}
      <fieldset className="st-form" disabled={!canEdit}>
        <div className="st-form-two">
          <Field label="Name people know you by">
            <input className="st-input" value={form.brand_name} maxLength={120} onChange={event => set('brand_name', event.target.value)} />
          </Field>
          <Field label="Tone">
            <select className="st-select" value={form.tone} onChange={event => set('tone', event.target.value)}>
              {TONES.map(item => <option key={item} value={item}>{item.charAt(0).toUpperCase() + item.slice(1)}</option>)}
            </select>
          </Field>
        </div>
        <Field label="How you talk to customers" hint="A few sentences. For example: short, upbeat, no slang, always mention free in-store setup.">
          <textarea className="st-textarea" rows={4} maxLength={2000} value={form.voice_notes} onChange={event => set('voice_notes', event.target.value)} />
        </Field>
        <div className="st-form-two">
          <Field label="Words to avoid" hint="Separate with commas">
            <input className="st-input" value={avoid} onChange={event => setAvoid(event.target.value)} placeholder="cheap, knockoff" />
          </Field>
          <Field label="Your hashtags" hint="Separate with commas, without #">
            <input className="st-input" value={tags} onChange={event => setTags(event.target.value)} placeholder="YourStore, PhoneCases" />
          </Field>
        </div>
        <Field label="Store link for a product" hint="Put {sku} where the product's SKU goes. Leave empty if posts should carry no link by default.">
          <input className="st-input" value={form.storefront_url_template} onChange={event => set('storefront_url_template', event.target.value)}
            placeholder="https://yourstore.com/products/{sku}" inputMode="url" />
        </Field>
        <div className="st-form-two">
          <div className="st-field">
            <span className="st-field-label">Brand color</span>
            <div className="st-brand-color">
              <input type="color" value={/^#[0-9a-f]{6}$/i.test(form.brand_color) ? form.brand_color : '#ff4f8b'} onChange={event => set('brand_color', event.target.value)} aria-label="Brand color" />
              <span>{form.brand_color || 'Studio default'}</span>
              {form.brand_color && <button type="button" className="st-link" onClick={() => set('brand_color', '')}>Use the default</button>}
            </div>
          </div>
          <div className="st-field">
            <span className="st-field-label">Logo</span>
            <div className="st-brand-logo">
              {logo ? <img src={getImageUrl(logo.url, 200)} alt="Your logo" /> : <span className="st-muted">No logo yet</span>}
              <input ref={file} type="file" accept="image/png,image/webp,image/jpeg" hidden
                onChange={event => { const picked = event.target.files?.[0]; if (picked) void uploadLogo(picked); event.target.value = '' }} />
              <Button small busy={busy === 'logo'} onClick={() => file.current?.click()}>{logo ? 'Replace' : 'Upload'}</Button>
            </div>
            <span className="st-field-hint">A PNG with a clear background works best.</span>
          </div>
        </div>
        <label className="st-check is-card">
          <input type="checkbox" checked={form.ai_assist} onChange={event => set('ai_assist', event.target.checked)} />
          <span>
            <b>Use AI to draft captions</b>
            <small>
              {status.ai_available
                ? 'When on, caption drafts are written by an AI model from the product record and this profile. Product names, your brand notes and public MSRP are sent to the model provider; costs, your prices and customer data never are. AI never posts: a person approves every post.'
                : 'AI drafting is not set up on this CIXCI environment yet. You can switch this on now; until then drafts are built from the product record.'}
            </small>
          </span>
        </label>
      </fieldset>
    </div>
  )
}
