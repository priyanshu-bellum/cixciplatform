// The first room: choose what to post, see it on the stage in every look, then open the editor.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getImageUrl } from '../../../lib/formatters'
import { studioApi, warmStudioImages } from '../api'
import type { StudioProduct, StudioStatus } from '../api'
import DocPreview from '../editor/DocPreview'
import { SIZES } from '../editor/engine'
import type { Doc } from '../editor/engine'
import { LOOKS, STUDIO_ACCENT } from '../editor/looks'
import type { Look, LookInput } from '../editor/looks'
import { useImages } from '../editor/useImages'
import { Button, Empty, Icon, Segmented } from '../ui'

const MAX_PRODUCTS = 6

/** Largest width at which a frame of this shape fits the element. */
function useFit(aspect: number, maxHeight: number) {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(360)
  useEffect(() => {
    const node = ref.current
    if (!node) return
    const measure = () => setWidth(Math.max(160, Math.floor(Math.min(node.clientWidth, maxHeight * aspect))))
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [aspect, maxHeight])
  return { ref, width }
}

interface Slide { step: number; doc: Doc; product: StudioProduct; look: Look }

/** While nothing is chosen the stage plays the buyer's own products through the looks. One picture
 *  dissolves into the next; a product whose image is still loading waits its turn out of sight. */
function Showreel({ products, brandName, accent, onPick, canCreate, onBlank }: {
  products: StudioProduct[]; brandName: string; accent: string
  onPick: (product: StudioProduct, look: string) => void; canCreate: boolean; onBlank: () => void
}) {
  const cast = useMemo(() => products.filter(product => product.images.length > 0), [products])
  const [step, setStep] = useState(0)
  const { ref, width } = useFit(1, 440)
  useEffect(() => {
    if (cast.length === 0 || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const timer = window.setInterval(() => setStep(value => value + 1), 4200)
    return () => window.clearInterval(timer)
  }, [cast.length])

  const product = cast.length ? cast[step % cast.length] : undefined
  const look = LOOKS[step % LOOKS.length]
  const media = product?.images[0].asset_id
  // The next product's image is fetched while this one is on, so the change never waits for it.
  const upcoming = cast.length > 1 ? cast[(step + 1) % cast.length].images[0].asset_id : undefined
  const { get, tick } = useImages([media, upcoming].filter((value): value is string => !!value))
  const pixels = media ? get(media) : undefined
  const doc = useMemo(() => product && pixels ? look.build({
    w: 1080, h: 1080, name: product.name, brand: brandName, device: product.devices[0] ?? '', msrp: null, accent,
    image: { media: media as string, w: pixels.naturalWidth, h: pixels.naturalHeight }, logo: null,
  }) : null, [product, pixels, look, brandName, accent, media, tick]) // eslint-disable-line react-hooks/exhaustive-deps

  // What is on the stage, and what it is replacing. A new picture is taken only once it can be drawn.
  const [slides, setSlides] = useState<{ now: Slide | null; before: Slide | null }>({ now: null, before: null })
  if (doc && product && slides.now?.doc !== doc) {
    setSlides({ now: { step, doc, product, look }, before: slides.now && slides.now.step !== step ? slides.now : slides.before })
  }
  const { now, before } = slides

  return (
    <div className="st-reel">
      <div className="st-reel-frame" ref={ref}>
        <div className="st-stage-lamp" aria-hidden="true" />
        <div className="st-reel-stack" style={{ width, height: width }}>
          {!now && <div className="st-reel-blank" style={{ width, height: width }} />}
          {[before, now].map((slide, index) => slide && (
            <button type="button" key={slide.step} className={`st-reel-shot ${index === 1 ? 'is-in' : 'is-out'}`} tabIndex={index === 1 ? 0 : -1} aria-hidden={index === 0}
              onClick={() => onPick(slide.product, slide.look.key)} aria-label={`Start with ${slide.product.name} in the ${slide.look.label} look`}>
              <DocPreview doc={slide.doc} width={width} />
            </button>
          ))}
        </div>
      </div>
      <div className="st-reel-words">
        <h2>{now ? 'Your products, ready for the feed' : 'The stage is empty'}</h2>
        <p>{now ? <>Now showing <b>{now.product.name}</b> in the {now.look.label} look. Pick a product on the left, or click this one.</> : 'Pick a product and it appears here in six looks.'}</p>
        {canCreate && <Button tone="quiet" onClick={onBlank}>Start with a blank canvas</Button>}
      </div>
    </div>
  )
}

export default function CreateView({ status }: { status: StudioStatus }) {
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [term, setTerm] = useState('')
  const [page, setPage] = useState(1)
  const [chosen, setChosen] = useState<StudioProduct[]>([])
  const [imageIndex, setImageIndex] = useState(0)
  const [size, setSize] = useState('square')
  const [look, setLook] = useState(LOOKS[0].key)

  useEffect(() => {
    const timer = window.setTimeout(() => { setTerm(search.trim()); setPage(1) }, 300)
    return () => window.clearTimeout(timer)
  }, [search])

  const { data, isLoading } = useQuery({
    queryKey: ['studio', 'products', term, page],
    queryFn: () => studioApi.products({ search: term || undefined, page }),
    placeholderData: keepPreviousData,
  })
  const { data: brand } = useQuery({ queryKey: ['studio', 'brand'], queryFn: studioApi.brand })
  const { data: logos } = useQuery({ queryKey: ['studio', 'assets', 'logo'], queryFn: () => studioApi.assets('logo') })

  const lead = chosen[0]
  const image = lead?.images[Math.min(imageIndex, Math.max(0, lead.images.length - 1))]
  const logo = logos?.find(asset => asset.id === brand?.logo_asset)
  const { get, tick } = useImages(image ? [image.asset_id] : [])
  const pixels = image ? get(image.asset_id) : undefined
  const frame = SIZES.find(item => item.key === size) ?? SIZES[0]
  const accent = brand?.brand_color || STUDIO_ACCENT
  const { ref: heroRef, width: heroWidth } = useFit(frame.w / frame.h, 380)

  const input: LookInput | null = useMemo(() => lead ? {
    w: frame.w, h: frame.h, name: lead.name, brand: brand?.brand_name ?? '', device: lead.devices[0] ?? '',
    msrp: null, accent,
    image: image && pixels ? { media: image.asset_id, w: pixels.naturalWidth, h: pixels.naturalHeight } : null,
    logo: logo ? { media: logo.media_asset, w: logo.width, h: logo.height } : null,
    // tick: the pixels arrive after the first render
  } : null, [lead, frame, brand, accent, image, pixels, logo, tick]) // eslint-disable-line react-hooks/exhaustive-deps

  // The picture a click would need next is fetched before the click: the first image of each
  // product on the shelf, then every image of the chosen one.
  const shelf = (data?.results ?? []).map(product => product.images[0]?.asset_id).filter(Boolean).join(',')
  useEffect(() => { if (shelf) warmStudioImages(shelf.split(',')) }, [shelf])
  const gallery = (lead?.images ?? []).map(item => item.asset_id).join(',')
  useEffect(() => { if (gallery) warmStudioImages(gallery.split(','), true) }, [gallery])

  // While a newly chosen picture is still coming, the stage keeps the last one under a veil
  // instead of flashing a look with nothing in it.
  const coming = !!image && !pixels
  const [steady, setSteady] = useState<LookInput | null>(null)
  if (!coming && steady !== input) setSteady(input)
  const staged = coming ? steady ?? input : input

  const toggle = (product: StudioProduct) => {
    setImageIndex(0)
    setChosen(current => current.some(item => item.id === product.id)
      ? current.filter(item => item.id !== product.id)
      : current.length >= MAX_PRODUCTS ? current : [...current, product])
  }

  const open = (blank = false) => {
    const params = new URLSearchParams({ size })
    if (chosen.length) params.set('products', chosen.map(item => item.id).join(','))
    if (!blank) params.set('look', look)
    if (image && !blank) params.set('image', image.asset_id)
    navigate(`/studio/editor?${params.toString()}`)
  }

  const products = data?.results ?? []
  const pages = data ? Math.ceil(data.count / data.page_size) : 1
  const canCreate = !!status.can?.create
  const current = LOOKS.find(item => item.key === look) ?? LOOKS[0]
  const docs = useMemo(() => staged ? new Map(LOOKS.map(item => [item.key, item.build(staged)])) : null, [staged])

  return (
    <div className="st-create">
      <section className="st-shelf" aria-label="Your products">
        <h1 className="st-h1">What are we posting?</h1>
        <p className="st-sub">These are the products you have added. Pick one, or a few for a group post.</p>
        <label className="st-search">
          <Icon name="search" />
          <input className="st-input" type="search" placeholder="Search by name, SKU or brand" value={search}
            onChange={event => setSearch(event.target.value)} aria-label="Search your products" />
        </label>
        {chosen.length > 0 && (
          <p className="st-chosen">
            <span>{chosen.length === 1 ? '1 product chosen' : `${chosen.length} products chosen for a group post`}{chosen.length >= MAX_PRODUCTS ? ' (the most a post takes)' : ''}</span>
            <button type="button" className="st-chip" onClick={() => { setChosen([]); setImageIndex(0) }}>Clear</button>
          </p>
        )}
        {!isLoading && products.length === 0 && (
          <Empty title={term ? 'No product matches that search' : 'You have not added any products yet'}
            action={!term ? <Link className="st-btn is-primary" to="/catalog">Open the catalog</Link> : undefined}>
            {term ? 'Try a different name or SKU.' : 'Add products in the CIXCI catalog. They show up here, ready to post.'}
          </Empty>
        )}
        <div className="st-tiles">
          {products.map(product => {
            const on = chosen.some(item => item.id === product.id)
            return (
              <button key={product.id} type="button" className={`st-tile${on ? ' is-on' : ''}`} aria-pressed={on} onClick={() => toggle(product)}
                onPointerEnter={() => product.images[0] && warmStudioImages([product.images[0].asset_id], true)}>
                <span className="st-tile-art">
                  {product.images[0]
                    ? <img src={getImageUrl(product.images[0].url, 400)} alt="" loading="lazy" />
                    : <span className="st-tile-none">No image</span>}
                </span>
                <span className="st-tile-name">{product.name}</span>
                <span className="st-tile-meta">{product.sku}</span>
              </button>
            )
          })}
        </div>
        {pages > 1 && (
          <div className="st-pager">
            <Button small tone="quiet" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <span>Page {page} of {pages}</span>
            <Button small tone="quiet" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </section>

      <section className="st-stage" aria-label="Looks">
        {!lead && (
          <Showreel products={products} brandName={brand?.brand_name ?? ''} accent={accent} canCreate={canCreate}
            onBlank={() => open(true)} onPick={(product, key) => { setChosen([product]); setImageIndex(0); setLook(key) }} />
        )}
        {lead && staged && docs && (
          <>
            <div className="st-stage-head">
              <div>
                <h2 className="st-h2">{lead.name}{chosen.length > 1 ? ` and ${chosen.length - 1} more` : ''}</h2>
                <p className="st-muted">
                  {lead.devices.length ? `Added for ${lead.devices.slice(0, 3).join(', ')}${lead.devices.length > 3 ? ` and ${lead.devices.length - 3} more` : ''}` : lead.sku}
                </p>
              </div>
              <div className="st-stage-go">
                {canCreate && <Button tone="primary" icon="create" onClick={() => open()}>Open in the editor</Button>}
                {canCreate && <Button tone="quiet" onClick={() => open(true)}>Blank canvas</Button>}
              </div>
            </div>
            {!canCreate && <p className="st-note">You can look around, but making images needs the "Create posts and images" permission.</p>}
            <div className="st-stage-tools">
              <Segmented label="Image size" value={size} onChange={setSize} options={SIZES.map(item => ({ value: item.key, label: item.label }))} />
              {lead.images.length > 1 && (
                <div className="st-thumbs" aria-label="Product images">
                  {lead.images.map((item, index) => (
                    <button key={item.asset_id} type="button" className={index === imageIndex ? 'is-on' : ''} onClick={() => setImageIndex(index)}
                      onPointerEnter={() => warmStudioImages([item.asset_id], true)}
                      aria-label={`Use image ${index + 1}`} aria-pressed={index === imageIndex}>
                      <img src={getImageUrl(item.url, 200)} alt="" loading="lazy" />
                    </button>
                  ))}
                </div>
              )}
            </div>
            {lead.images.length === 0 && <p className="st-note">CIXCI has no image for this product. You can still write a post and add your own image in the editor.</p>}
            <div className={`st-hero${coming ? ' is-coming' : ''}`} ref={heroRef} aria-busy={coming}>
              <div className="st-stage-lamp" aria-hidden="true" />
              <button type="button" key={`${look}:${size}:${staged.image?.media ?? ''}`} className="st-hero-shot" onClick={() => canCreate && open()}
                aria-label={`Open the ${current.label} look in the editor`}>
                <DocPreview doc={docs.get(current.key) ?? current.build(staged)} width={heroWidth} />
              </button>
            </div>
            <div className="st-strip" role="radiogroup" aria-label="Look">
              {LOOKS.map(item => (
                <button key={item.key} type="button" role="radio" aria-checked={item.key === look} className={`st-strip-item${item.key === look ? ' is-on' : ''}`}
                  onClick={() => setLook(item.key)} title={item.hint}>
                  <DocPreview doc={docs.get(item.key) ?? item.build(staged)} width={size === 'landscape' ? 132 : size === 'story' ? 62 : 92} />
                  <span>{item.label}</span>
                </button>
              ))}
            </div>
            <p className="st-muted st-strip-hint">{current.hint}. Everything on it can be changed in the editor.</p>
          </>
        )}
      </section>
    </div>
  )
}
