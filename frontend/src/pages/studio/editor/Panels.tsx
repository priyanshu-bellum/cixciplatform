// Side panels of the image editor: what can be added (left) and the selected layer's settings (right).
import { memo, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { getImageUrl } from '../../../lib/formatters'
import { warmStudioImages } from '../api'
import type { StudioAsset, StudioProduct } from '../api'
import { Button, Icon, Segmented } from '../ui'
import type { IconName } from '../ui'
import type { Background, Doc, FontKey, ImageLayer, Layer, ShapeLayer, TextLayer } from './engine'
import { FONTS } from './engine'
import { LOOKS } from './looks'

const SWATCHES = ['#ffffff', '#f4ede4', '#15101c', '#ff4f8b', '#ffc857', '#7ce0c3', '#6f8cff', '#e5484d']

const BACKDROPS: { label: string; bg: Background }[] = [
  { label: 'Stage', bg: { type: 'spot', a: '#3b2f52', b: '#0f0b16' } },
  { label: 'Paper', bg: { type: 'spot', a: '#ffffff', b: '#e6ded3' } },
  { label: 'Rose', bg: { type: 'linear', a: '#ff8fb3', b: '#ff4f8b', angle: 35 } },
  { label: 'Sun', bg: { type: 'linear', a: '#ffe29a', b: '#ffb347', angle: 60 } },
  { label: 'Mint', bg: { type: 'linear', a: '#c9f5e7', b: '#5fcfae', angle: 120 } },
  { label: 'Night', bg: { type: 'linear', a: '#27304f', b: '#0f1220', angle: 90 } },
  { label: 'White', bg: { type: 'solid', a: '#ffffff' } },
  { label: 'Ink', bg: { type: 'solid', a: '#15101c' } },
]

const backdropCss = (bg: Background) => bg.type === 'solid' ? bg.a
  : bg.type === 'linear' ? `linear-gradient(${bg.angle + 90}deg, ${bg.a}, ${bg.b})`
    : `radial-gradient(circle at 50% 42%, ${bg.a}, ${bg.b})`

function Range({ label, value, min, max, step = 1, unit = '', onChange }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string; onChange: (value: number) => void
}) {
  return (
    <label className="st-range">
      <span>{label}<output>{Math.round(value * 100) / 100}{unit}</output></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={event => onChange(Number(event.target.value))} />
    </label>
  )
}

function Color({ label, value, onChange, extra }: { label: string; value: string; onChange: (value: string) => void; extra?: string[] }) {
  const colors = [...new Set([...(extra ?? []), ...SWATCHES])]
  return (
    <div className="st-color">
      <span className="st-field-label">{label}</span>
      <div className="st-swatches">
        {colors.map(color => (
          <button key={color} type="button" style={{ background: color }} className={color.toLowerCase() === value.toLowerCase() ? 'is-on' : ''}
            onClick={() => onChange(color)} aria-label={`${label} ${color}`} />
        ))}
        <label className="st-swatch-pick" title="Any color">
          <input type="color" value={/^#[0-9a-f]{6}$/i.test(value) ? value : '#ffffff'} onChange={event => onChange(event.target.value)} aria-label={`${label}, any color`} />
        </label>
      </div>
    </div>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return <section className="st-group"><h3>{title}</h3>{children}</section>
}

// ── Left: add things ─────────────────────────────────────────────────────────

type Drawer = 'images' | 'text' | 'shapes' | 'looks'
const DRAWERS: { key: Drawer; label: string; icon: IconName }[] = [
  { key: 'images', label: 'Images', icon: 'image' }, { key: 'text', label: 'Text', icon: 'text' },
  { key: 'shapes', label: 'Shapes', icon: 'shape' }, { key: 'looks', label: 'Looks', icon: 'look' },
]
const SHAPES: { shape: 'rect' | 'circle' | 'pill' | 'burst'; label: string }[] = [
  { shape: 'rect', label: 'Block' }, { shape: 'circle', label: 'Circle' }, { shape: 'pill', label: 'Pill' }, { shape: 'burst', label: 'Burst' },
]

export interface Facts { name: string; device: string; msrp: string | null; brand: string }

function AddPanelInner({ products, uploads, facts, used, arriving, onImage, onRemoveImage, onText, onShape, onUpload, onLook, uploading }: {
  products: StudioProduct[]
  uploads: StudioAsset[]
  facts: Facts
  used: string            // media ids on the canvas, comma separated
  arriving: string        // media ids being fetched for the canvas, comma separated
  onImage: (media: string) => void
  onRemoveImage: (media: string) => void
  onText: (text: string, kind: 'heading' | 'line' | 'label') => void
  onShape: (shape: 'rect' | 'circle' | 'pill' | 'burst') => void
  onUpload: (file: File) => void
  onLook: (key: string) => void
  uploading: boolean
}) {
  const file = useRef<HTMLInputElement>(null)
  const onCanvas = new Set(used ? used.split(',') : [])
  const onTheWay = new Set(arriving ? arriving.split(',') : [])
  // Every picture offered here is fetched ahead, so a click lands on the canvas at once.
  const offered = [...products.flatMap(product => product.images.map(image => image.asset_id)), ...uploads.map(asset => asset.media_asset)].join(',')
  useEffect(() => { if (offered) warmStudioImages(offered.split(',')) }, [offered])
  const thumb = (media: string, url: string, label: string) => (
    <span key={media} className={`st-add-thumb${onCanvas.has(media) ? ' is-on' : ''}${onTheWay.has(media) ? ' is-arriving' : ''}`}>
      <button type="button" onClick={() => onImage(media)} onPointerEnter={() => warmStudioImages([media], true)} aria-busy={onTheWay.has(media)}
        aria-label={`Add ${label}`} title={onTheWay.has(media) ? 'Coming to the canvas' : onCanvas.has(media) ? 'On the canvas. Click to add it again' : 'Add to the canvas'}>
        <img src={getImageUrl(url, 200)} alt="" loading="lazy" />
      </button>
      {onCanvas.has(media) && <button type="button" className="st-add-thumb-x" onClick={() => onRemoveImage(media)} aria-label={`Remove ${label} from the canvas`} title="Remove from the canvas">×</button>}
    </span>
  )
  const factChips: { label: string; text: string; kind: 'heading' | 'line' | 'label' }[] = [
    ...(facts.name ? [{ label: 'Product name', text: facts.name, kind: 'heading' as const }] : []),
    ...(facts.device ? [{ label: 'Fits device', text: `Fits ${facts.device}`, kind: 'line' as const }] : []),
    ...(facts.msrp ? [{ label: 'MSRP', text: `MSRP $${facts.msrp}`, kind: 'label' as const }] : []),
    ...(facts.brand ? [{ label: 'Your name', text: facts.brand, kind: 'line' as const }] : []),
  ]
  // One drawer open at a time, so the thing being added is never a scroll away.
  const [drawer, setDrawer] = useState<Drawer>('images')
  return (
    <aside className="st-panel st-panel-add" aria-label="Add to the image">
      <div className="st-drawers" role="tablist" aria-label="What to add">
        {DRAWERS.map(item => (
          <button key={item.key} type="button" role="tab" aria-selected={drawer === item.key} className={drawer === item.key ? 'is-on' : ''} onClick={() => setDrawer(item.key)}>
            <Icon name={item.icon} size={19} /><span>{item.label}</span>
          </button>
        ))}
      </div>
      {drawer === 'images' && (
        <>
          <Group title="Product images">
            {products.length === 0 && <p className="st-muted">No product chosen for this image.</p>}
            {products.map(product => (
              <div key={product.id} className="st-add-product">
                <span className="st-add-product-name">{product.name}</span>
                <div className="st-add-images">
                  {product.images.map(image => thumb(image.asset_id, image.url, `image of ${product.name}`))}
                  {product.images.length === 0 && <span className="st-muted">No image on file</span>}
                </div>
              </div>
            ))}
          </Group>
          <Group title="Your images">
            <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden
              onChange={event => { const picked = event.target.files?.[0]; if (picked) onUpload(picked); event.target.value = '' }} />
            <Button small icon="upload" busy={uploading} onClick={() => file.current?.click()}>{uploading ? 'Uploading' : 'Upload an image'}</Button>
            <div className="st-add-images">
              {uploads.map(asset => thumb(asset.media_asset, asset.url, asset.name || asset.kind))}
            </div>
          </Group>
        </>
      )}
      {drawer === 'text' && (
        <>
          <Group title="Add text">
            <div className="st-type-picks">
              <button type="button" className="is-heading" onClick={() => onText('Your headline', 'heading')}>Heading</button>
              <button type="button" className="is-line" onClick={() => onText('A line of text', 'line')}>A line of text</button>
              <button type="button" className="is-label" onClick={() => onText('Label', 'label')}><span>Label</span></button>
            </div>
          </Group>
          {factChips.length > 0 && (
            <Group title="From the product record">
              <div className="st-facts">
                {factChips.map(chip => (
                  <button key={chip.label} type="button" onClick={() => onText(chip.text, chip.kind)}>
                    <small>{chip.label}</small><span>{chip.text}</span>
                  </button>
                ))}
              </div>
            </Group>
          )}
        </>
      )}
      {drawer === 'shapes' && (
        <Group title="Add a shape">
          <div className="st-shape-picks">
            {SHAPES.map(item => (
              <button key={item.shape} type="button" onClick={() => onShape(item.shape)}><i className={`is-${item.shape}`} /><span>{item.label}</span></button>
            ))}
          </div>
        </Group>
      )}
      {drawer === 'looks' && (
        <Group title="Looks">
          <p className="st-muted">A look replaces what is on the canvas.</p>
          <div className="st-look-chips">
            {LOOKS.map(look => (
              <button key={look.key} type="button" onClick={() => onLook(look.key)} title={look.hint}>
                <i style={{ background: `linear-gradient(135deg, ${look.swatch[0]}, ${look.swatch[1]})` }} /><span>{look.label}</span>
              </button>
            ))}
          </div>
        </Group>
      )}
    </aside>
  )
}

export const AddPanel = memo(AddPanelInner)

// ── Right: settings ──────────────────────────────────────────────────────────

type Patch<T> = (patch: Partial<T>, key?: string) => void

export type Edge = 'left' | 'center' | 'right' | 'top' | 'middle' | 'bottom'
const EDGES: { edge: Edge; label: string }[] = [
  { edge: 'left', label: 'Left' }, { edge: 'center', label: 'Center' }, { edge: 'right', label: 'Right' },
  { edge: 'top', label: 'Top' }, { edge: 'middle', label: 'Middle' }, { edge: 'bottom', label: 'Bottom' },
]

function Arrange({ onOrder, onDuplicate, onDelete, onAlign }: {
  onOrder: (direction: 1 | -1) => void; onDuplicate: () => void; onDelete: () => void; onAlign: (edge: Edge) => void
}) {
  return (
    <Group title="Arrange">
      <div className="st-align" role="group" aria-label="Line up with the frame">
        {EDGES.map(item => <button key={item.edge} type="button" onClick={() => onAlign(item.edge)}>{item.label}</button>)}
      </div>
      <div className="st-row">
        <Button small icon="forward" onClick={() => onOrder(1)}>Forward</Button>
        <Button small icon="backward" onClick={() => onOrder(-1)}>Back</Button>
        <Button small icon="copy" onClick={onDuplicate}>Duplicate</Button>
        <Button small icon="trash" tone="danger" onClick={onDelete}>Delete</Button>
      </div>
    </Group>
  )
}

function ImageSettings({ layer, doc, patch }: { layer: ImageLayer; doc: Doc; patch: Patch<ImageLayer> }) {
  const ratio = layer.h / (layer.w || 1)
  return (
    <>
      <Group title="Background">
        <Button small icon="cut" tone={layer.knockout ? 'plain' : 'primary'} onClick={() => patch({ knockout: !layer.knockout })}>
          {layer.knockout ? 'Put the background back' : 'Remove the background'}
        </Button>
        {layer.knockout && <Range label="How much to remove" min={6} max={90} value={layer.tolerance} onChange={value => patch({ tolerance: value }, 'tolerance')} />}
        <p className="st-muted">
          {layer.knockout ? 'Edges still showing? Slide right. Parts of the product missing? Slide left.'
            : 'For photos on white or one flat color. The product picture kept in CIXCI is not changed.'}
        </p>
      </Group>
      <Group title="Image">
        <Range label="Size" unit="%" min={5} max={160} value={Math.round((layer.w / doc.w) * 100)}
          onChange={value => patch({ w: (doc.w * value) / 100, h: ((doc.w * value) / 100) * ratio }, 'size')} />
        <Range label="Turn" unit="°" min={-180} max={180} value={layer.rot} onChange={value => patch({ rot: value }, 'rot')} />
        <Range label="See-through" unit="%" min={10} max={100} value={Math.round(layer.opacity * 100)} onChange={value => patch({ opacity: value / 100 }, 'opacity')} />
        <Range label="Rounded corners" min={0} max={Math.round(Math.min(layer.w, layer.h) / 2)} value={Math.round(layer.radius)} onChange={value => patch({ radius: value }, 'radius')} />
        <div className="st-row">
          <Button small onClick={() => patch({ flip: !layer.flip })}>Flip</Button>
          <Button small onClick={() => {
            const scale = Math.max(doc.w / layer.w, doc.h / layer.h)
            patch({ w: layer.w * scale, h: layer.h * scale, x: doc.w / 2, y: doc.h / 2, rot: 0 })
          }}>Fill the frame</Button>
        </div>
      </Group>
      <Group title="Light">
        <Range label="Shadow" unit="%" min={0} max={100} value={Math.round(layer.shadow * 100)} onChange={value => patch({ shadow: value / 100 }, 'shadow')} />
        <Range label="Brightness" unit="%" min={50} max={150} value={layer.brightness} onChange={value => patch({ brightness: value }, 'brightness')} />
        <Range label="Contrast" unit="%" min={50} max={150} value={layer.contrast} onChange={value => patch({ contrast: value }, 'contrast')} />
        <Range label="Color strength" unit="%" min={0} max={200} value={layer.saturate} onChange={value => patch({ saturate: value }, 'saturate')} />
        <Range label="Black and white" unit="%" min={0} max={100} value={layer.gray ?? 0} onChange={value => patch({ gray: value }, 'gray')} />
        <Range label="Soften" min={0} max={20} value={layer.blur ?? 0} onChange={value => patch({ blur: value }, 'blur')} />
        <Range label="Floor reflection" unit="%" min={0} max={100} value={Math.round((layer.reflect ?? 0) * 100)} onChange={value => patch({ reflect: value / 100 }, 'reflect')} />
        <Button small tone="quiet" onClick={() => patch({ brightness: 100, contrast: 100, saturate: 100, gray: 0, blur: 0 })}>Reset light</Button>
      </Group>
    </>
  )
}

function TextSettings({ layer, doc, patch, accent, focusRef }: {
  layer: TextLayer; doc: Doc; patch: Patch<TextLayer>; accent: string; focusRef: React.RefObject<HTMLTextAreaElement | null>
}) {
  return (
    <>
      <Group title="Text">
        <textarea ref={focusRef} className="st-textarea" rows={3} value={layer.text} onChange={event => patch({ text: event.target.value }, 'text')} aria-label="Text" />
        <div className="st-fonts" role="radiogroup" aria-label="Typeface">
          {(Object.keys(FONTS) as FontKey[]).map(key => (
            <button key={key} type="button" role="radio" aria-checked={layer.font === key} className={layer.font === key ? 'is-on' : ''}
              style={{ fontFamily: FONTS[key].css }} onClick={() => patch({ font: key })}>{FONTS[key].label}</button>
          ))}
        </div>
        <Range label="Size" min={14} max={Math.round(doc.w * 0.3)} value={layer.size} onChange={value => patch({ size: value }, 'size')} />
        <Segmented label="Weight" value={String(layer.weight)} onChange={value => patch({ weight: Number(value) })}
          options={[{ value: '400', label: 'Light' }, { value: '600', label: 'Medium' }, { value: '800', label: 'Heavy' }]} />
        <Segmented label="Alignment" value={layer.align} onChange={value => patch({ align: value })}
          options={[{ value: 'left', label: 'Left' }, { value: 'center', label: 'Center' }, { value: 'right', label: 'Right' }]} />
        <Color label="Text color" value={layer.color} onChange={value => patch({ color: value })} extra={[accent]} />
        <label className="st-check">
          <input type="checkbox" checked={!!layer.upper} onChange={event => patch({ upper: event.target.checked })} />
          <span>All capitals</span>
        </label>
      </Group>
      <Group title="Effects">
        <Range label="Shadow" unit="%" min={0} max={100} value={Math.round((layer.shadow ?? 0) * 100)} onChange={value => patch({ shadow: value / 100 }, 'shadow')} />
        <label className="st-check">
          <input type="checkbox" checked={!!layer.stroke} onChange={event => patch({ stroke: event.target.checked ? '#15101c' : null, strokeWidth: layer.strokeWidth || Math.max(2, Math.round(layer.size * 0.05)) })} />
          <span>Outline</span>
        </label>
        {layer.stroke && (
          <>
            <Color label="Outline color" value={layer.stroke} onChange={value => patch({ stroke: value })} extra={[accent]} />
            <Range label="Outline width" min={1} max={Math.max(8, Math.round(layer.size * 0.2))} value={layer.strokeWidth ?? 2} onChange={value => patch({ strokeWidth: value }, 'strokeWidth')} />
          </>
        )}
      </Group>
      <Group title="Spacing">
        <Range label="Line width" min={80} max={doc.w} value={Math.round(layer.width)} onChange={value => patch({ width: value }, 'width')} />
        <Range label="Line height" min={0.8} max={1.8} step={0.02} value={layer.lineHeight} onChange={value => patch({ lineHeight: value }, 'lineHeight')} />
        <Range label="Letter spacing" min={-6} max={24} value={layer.spacing} onChange={value => patch({ spacing: value }, 'spacing')} />
        <Range label="Turn" unit="°" min={-180} max={180} value={layer.rot} onChange={value => patch({ rot: value }, 'rot')} />
      </Group>
      <Group title="Plate behind the text">
        <label className="st-check">
          <input type="checkbox" checked={layer.plate !== null} onChange={event => patch({ plate: event.target.checked ? '#15101c' : null })} />
          <span>Show a plate</span>
        </label>
        {layer.plate !== null && (
          <>
            <Color label="Plate color" value={layer.plate} onChange={value => patch({ plate: value })} extra={[accent]} />
            <Range label="Padding" min={4} max={80} value={layer.platePad} onChange={value => patch({ platePad: value }, 'platePad')} />
            <Range label="Rounded corners" min={0} max={200} value={Math.min(layer.plateRadius, 200)} onChange={value => patch({ plateRadius: value }, 'plateRadius')} />
          </>
        )}
      </Group>
    </>
  )
}

function ShapeSettings({ layer, doc, patch, accent }: { layer: ShapeLayer; doc: Doc; patch: Patch<ShapeLayer>; accent: string }) {
  return (
    <Group title="Shape">
      <Color label="Fill" value={layer.fill} onChange={value => patch({ fill: value })} extra={[accent]} />
      <Range label="Width" min={10} max={Math.round(doc.w * 1.6)} value={Math.round(layer.w)} onChange={value => patch({ w: value }, 'w')} />
      <Range label="Height" min={10} max={Math.round(doc.h * 1.6)} value={Math.round(layer.h)} onChange={value => patch({ h: value }, 'h')} />
      {layer.shape === 'rect' && <Range label="Rounded corners" min={0} max={Math.round(Math.min(layer.w, layer.h) / 2)} value={Math.round(Math.min(layer.radius, Math.min(layer.w, layer.h) / 2))} onChange={value => patch({ radius: value }, 'radius')} />}
      <Range label="Turn" unit="°" min={-180} max={180} value={layer.rot} onChange={value => patch({ rot: value }, 'rot')} />
      <Range label="See-through" unit="%" min={10} max={100} value={Math.round(layer.opacity * 100)} onChange={value => patch({ opacity: value / 100 }, 'opacity')} />
    </Group>
  )
}

const layerName = (layer: Layer, names: Record<string, string> = {}) => layer.type === 'text' ? (layer.text.split('\n')[0].slice(0, 28) || 'Text')
  : layer.type === 'image' ? (names[layer.media] || 'Image').slice(0, 28) : layer.shape === 'circle' ? 'Circle' : layer.shape === 'burst' ? 'Burst' : 'Block'

function SettingsPanelInner({ doc, selected, accent, names, patchLayer, setBackground, onSelect, onOrder, onDuplicate, onDelete, onAlign, textFocus }: {
  doc: Doc
  selected: Layer | null
  accent: string
  names: Record<string, string>
  patchLayer: (id: string, patch: Partial<Layer>, key?: string) => void
  setBackground: (bg: Background, key?: string) => void
  onSelect: (id: string | null) => void
  onOrder: (id: string, direction: 1 | -1) => void
  onDuplicate: (id: string) => void
  onDelete: (id: string) => void
  onAlign: (id: string, edge: Edge) => void
  textFocus: React.RefObject<HTMLTextAreaElement | null>
}) {
  const bg = doc.bg
  return (
    <aside className="st-panel st-panel-settings" aria-label="Settings">
      {selected && (
        <>
          {selected.type === 'image' && <ImageSettings layer={selected} doc={doc} patch={(patch, key) => patchLayer(selected.id, patch, key)} />}
          {selected.type === 'text' && <TextSettings layer={selected} doc={doc} accent={accent} focusRef={textFocus} patch={(patch, key) => patchLayer(selected.id, patch, key)} />}
          {selected.type === 'shape' && <ShapeSettings layer={selected} doc={doc} accent={accent} patch={(patch, key) => patchLayer(selected.id, patch, key)} />}
          <Arrange onOrder={direction => onOrder(selected.id, direction)} onDuplicate={() => onDuplicate(selected.id)} onDelete={() => onDelete(selected.id)}
            onAlign={edge => onAlign(selected.id, edge)} />
        </>
      )}
      {!selected && (
        <Group title="Backdrop">
          <div className="st-backdrops">
            {BACKDROPS.map(item => (
              <button key={item.label} type="button" onClick={() => setBackground(item.bg)} aria-label={`${item.label} backdrop`}>
                <i style={{ background: backdropCss(item.bg) }} /><span>{item.label}</span>
              </button>
            ))}
          </div>
          <Segmented label="Backdrop kind" value={bg.type} onChange={value => setBackground(
            value === 'solid' ? { type: 'solid', a: bg.a }
              : value === 'linear' ? { type: 'linear', a: bg.a, b: 'b' in bg ? bg.b : '#15101c', angle: 'angle' in bg ? bg.angle : 45 }
                : { type: 'spot', a: bg.a, b: 'b' in bg ? bg.b : '#15101c' })}
            options={[{ value: 'solid', label: 'One color' }, { value: 'linear', label: 'Blend' }, { value: 'spot', label: 'Spotlight' }]} />
          <Color label={bg.type === 'spot' ? 'Light' : 'Color'} value={bg.a} onChange={value => setBackground({ ...bg, a: value })} extra={[accent]} />
          {bg.type !== 'solid' && <Color label={bg.type === 'spot' ? 'Wall' : 'Second color'} value={bg.b} onChange={value => setBackground({ ...bg, b: value })} extra={[accent]} />}
          {bg.type === 'linear' && <Range label="Direction" unit="°" min={0} max={360} value={bg.angle} onChange={value => setBackground({ ...bg, angle: value }, 'angle')} />}
        </Group>
      )}
      <Group title="Layers">
        {doc.layers.length === 0 && <p className="st-muted">Nothing on the canvas yet. Add a product image or text from the left.</p>}
        <ol className="st-layers">
          {[...doc.layers].reverse().map(layer => (
            <li key={layer.id}>
              <button type="button" className={layer.id === selected?.id ? 'is-on' : ''} onClick={() => onSelect(layer.id)}>
                <span className="st-layer-kind"><Icon name={layer.type === 'text' ? 'text' : layer.type === 'image' ? 'image' : 'shape'} size={15} /></span>
                <span className={layer.hidden ? 'is-off' : ''}>{layerName(layer, names)}</span>
              </button>
              <button type="button" className="st-layer-flag" aria-pressed={!!layer.hidden} onClick={() => patchLayer(layer.id, { hidden: !layer.hidden })}
                title={layer.hidden ? 'Show' : 'Hide'} aria-label={layer.hidden ? 'Show' : 'Hide'}><Icon name={layer.hidden ? 'eyeOff' : 'eye'} size={15} /></button>
              <button type="button" className="st-layer-flag" aria-pressed={!!layer.locked} onClick={() => patchLayer(layer.id, { locked: !layer.locked })}
                title={layer.locked ? 'Unlock' : 'Lock in place'} aria-label={layer.locked ? 'Unlock' : 'Lock in place'}><Icon name={layer.locked ? 'lock' : 'unlock'} size={15} /></button>
              <button type="button" className="st-layer-flag is-x" onClick={() => onDelete(layer.id)} aria-label={`Remove ${layerName(layer, names)}`} title="Remove"><Icon name="trash" size={15} /></button>
            </li>
          ))}
        </ol>
        {selected && <Button small tone="quiet" onClick={() => onSelect(null)}>Edit the backdrop</Button>}
      </Group>
    </aside>
  )
}

// Where a layer sits does not show in this panel, so moving one does not redraw it.
const sameButPlace = (a: Layer, b: Layer) => {
  if (a === b) return true
  const left = a as unknown as Record<string, unknown>, right = b as unknown as Record<string, unknown>
  for (const key of Object.keys(left)) if (key !== 'x' && key !== 'y' && left[key] !== right[key]) return false
  return Object.keys(left).length === Object.keys(right).length
}

export const SettingsPanel = memo(SettingsPanelInner, (before, after) =>
  before.accent === after.accent && before.names === after.names && before.selected?.id === after.selected?.id
  && before.doc.bg === after.doc.bg && before.doc.w === after.doc.w && before.doc.h === after.doc.h
  && before.doc.layers.length === after.doc.layers.length
  && before.doc.layers.every((layer, index) => sameButPlace(layer, after.doc.layers[index])))
