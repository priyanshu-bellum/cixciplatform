// Images and videos the company made in the studio or brought in.
import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getImageUrl } from '../../../lib/formatters'
import { clock, errorMessage, studioApi } from '../api'
import type { StudioAsset, StudioStatus } from '../api'
import { Button, ConfirmButton, Empty, Modal, PlayMark, VideoPlayer, useToast, when } from '../ui'

export default function LibraryView({ status }: { status: StudioStatus }) {
  const navigate = useNavigate()
  const toast = useToast()
  const queryClient = useQueryClient()
  const file = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<StudioAsset | null>(null)
  const [removing, setRemoving] = useState(false)
  const { data: assets, isLoading } = useQuery({ queryKey: ['studio', 'assets'], queryFn: () => studioApi.assets() })
  const canCreate = !!status.can?.create
  const rows = (assets ?? []).filter(asset => asset.kind !== 'logo')

  const upload = async (picked: File) => {
    setBusy(true)
    try {
      const form = new FormData()
      form.append('file', picked)
      form.append('kind', 'upload')
      form.append('name', picked.name.slice(0, 120))
      await studioApi.saveAsset(form)
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      toast('Image added', 'good')
    } catch (error) {
      toast(errorMessage(error, 'The image could not be uploaded.'), 'bad')
    } finally {
      setBusy(false)
    }
  }

  const remove = async (asset: StudioAsset) => {
    setRemoving(true)
    try {
      await studioApi.deleteAsset(asset.id)
      void queryClient.invalidateQueries({ queryKey: ['studio', 'assets'] })
      setOpen(null)
      toast(asset.is_video ? 'Video deleted' : 'Image deleted', 'good')
    } catch (error) {
      toast(errorMessage(error, 'It could not be deleted.'), 'bad')
    } finally {
      setRemoving(false)
    }
  }

  return (
    <div className="st-page">
      <div className="st-page-head">
        <div>
          <h1 className="st-h1">Images and videos</h1>
          <p className="st-sub">Made here or uploaded by your team. Product pictures in CIXCI stay as they are.</p>
        </div>
        {canCreate && (
          <div className="st-row">
            <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden
              onChange={event => { const picked = event.target.files?.[0]; if (picked) void upload(picked); event.target.value = '' }} />
            <Button busy={busy} onClick={() => file.current?.click()}>Upload an image</Button>
            <Link to="/studio" className="st-btn is-primary">Make an image</Link>
          </div>
        )}
      </div>
      {!isLoading && rows.length === 0 && (
        <Empty title="Nothing here yet" action={canCreate ? <Link to="/studio" className="st-btn is-primary">Make one from a product</Link> : undefined}>
          Images and videos you save in the editor are kept here, ready for any post.
        </Empty>
      )}
      <div className="st-library">
        {rows.map(asset => (
          <button key={asset.id} type="button" className="st-library-item" onClick={() => setOpen(asset)}>
            <div className="st-thumb">
              <img src={getImageUrl(asset.url, 400)} alt={asset.name} loading="lazy" style={{ aspectRatio: `${asset.width || 1} / ${asset.height || 1}` }} />
              <PlayMark asset={asset} />
            </div>
            <span>{asset.name || 'Untitled'}</span>
            <small>{asset.is_video ? `Video, ${clock(asset.duration_ms)}` : asset.kind === 'upload' ? 'Uploaded' : 'Made here'}, {asset.width} × {asset.height}</small>
          </button>
        ))}
      </div>
      {open && (
        <Modal title={open.name || 'Untitled'} wide onClose={() => setOpen(null)} actions={
          <>
            {canCreate && <ConfirmButton busy={removing} confirm="Delete it for good?" onConfirm={() => void remove(open)}>Delete</ConfirmButton>}
            {canCreate && open.has_design && <Button onClick={() => navigate(`/studio/editor?asset=${open.id}`)}>{open.is_video ? 'Open the design' : 'Edit'}</Button>}
            {canCreate && <Button tone="primary" onClick={() => navigate(`/studio/compose?assets=${open.id}${open.product_ids.length ? `&products=${open.product_ids.join(',')}` : ''}`)}>Write a post with it</Button>}
          </>
        }>
          {open.is_video ? <VideoPlayer asset={open} className="st-library-full" /> : <img className="st-library-full" src={getImageUrl(open.url, 800)} alt={open.name} />}
          <p className="st-muted">{open.is_video ? `MP4, ${clock(open.duration_ms)}, no sound, ` : ''}{open.width} × {open.height}. Last changed {when(open.updated_at)}{open.updated_by ? ` by ${open.updated_by}` : ''}.</p>
        </Modal>
      )}
    </div>
  )
}
