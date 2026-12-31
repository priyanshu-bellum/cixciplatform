// Every post of the company, grouped by where it stands.
import { useEffect } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getImageUrl } from '../../../lib/formatters'
import { NETWORK_LABEL, errorMessage, studioApi } from '../api'
import type { Post, PostStatus, StudioStatus } from '../api'
import { ConfirmButton, Empty, PlayMark, StatusTag, useToast, when } from '../ui'

const LANES: { title: string; hint: string; statuses: PostStatus[] }[] = [
  { title: 'Needs you', hint: 'Held, failed or waiting to be checked', statuses: ['review_required', 'failed', 'status_unknown', 'partially_published'] },
  { title: 'Drafts', hint: 'Not approved yet', statuses: ['draft'] },
  { title: 'Ready and scheduled', hint: 'Approved, or waiting for its time', statuses: ['approved', 'scheduled', 'processing'] },
  { title: 'Published', hint: 'Live on your accounts', statuses: ['published'] },
]

const DELETABLE: PostStatus[] = ['draft', 'review_required', 'cancelled']

function Card({ post, onDelete }: { post: Post; onDelete?: (post: Post) => void }) {
  const cover = post.assets[0]
  return (
    <div className="st-post-row">
    <Link to={`/studio/compose/${post.id}`} className="st-post-card">
      <span className="st-post-cover">{cover ? <><img src={getImageUrl(cover.url, 400)} alt="" loading="lazy" /><PlayMark asset={cover} /></> : <span>No image</span>}</span>
      <span className="st-post-body">
        <StatusTag status={post.status} />
        <span className="st-post-caption">{post.caption || 'No caption yet'}</span>
        <span className="st-post-meta">
          {post.status === 'scheduled' ? `Goes out ${when(post.scheduled_at)}`
            : post.status === 'published' ? `Published ${when(post.published_at)}`
              : `Edited ${when(post.updated_at)}`}
          {post.networks.length > 0 && `, ${post.networks.map(network => NETWORK_LABEL[network]).join(', ')}`}
        </span>
        {post.hold_reason && post.status !== 'published' && <span className="st-post-reason">{post.hold_reason}</span>}
      </span>
    </Link>
    {onDelete && DELETABLE.includes(post.status) && (
      <ConfirmButton small className="st-post-delete" confirm="Yes, delete" onConfirm={() => onDelete(post)}>Delete</ConfirmButton>
    )}
    </div>
  )
}

export default function PostsView({ status }: { status: StudioStatus }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { data: posts, isLoading } = useQuery({ queryKey: ['studio', 'posts'], queryFn: studioApi.posts, refetchInterval: 30_000 })
  const queryClient = useQueryClient()
  const toast = useToast()
  // The card leaves the page at once; if the server refuses, the list is read again and it comes back.
  const remove = async (post: Post) => {
    queryClient.setQueryData(['studio', 'posts'], (current: Post[] | undefined) => (current ?? []).filter(row => row.id !== post.id))
    try {
      await studioApi.deletePost(post.id)
      toast('Post deleted', 'good')
    } catch (error) {
      toast(errorMessage(error, 'The post could not be deleted.'), 'bad')
    } finally {
      void queryClient.invalidateQueries({ queryKey: ['studio', 'posts'] })
    }
  }
  const onDelete = status.can?.create ? remove : undefined

  // A notification links here with ?post=<id>.
  const linked = params.get('post')
  useEffect(() => { if (linked) navigate(`/studio/compose/${linked}`, { replace: true }) }, [linked, navigate])

  const cancelled = (posts ?? []).filter(post => post.status === 'cancelled')
  return (
    <div className="st-page">
      <div className="st-page-head">
        <div>
          <h1 className="st-h1">Posts</h1>
          <p className="st-sub">Nothing goes out until someone approves it.</p>
        </div>
        {status.can?.create && <Link to="/studio" className="st-btn is-primary">New post</Link>}
      </div>
      {!isLoading && (posts ?? []).length === 0 && (
        <Empty title="No posts yet" action={status.can?.create ? <Link to="/studio" className="st-btn is-primary">Make the first one</Link> : undefined}>
          Pick a product on the Create page, make an image, then write the post.
        </Empty>
      )}
      <div className="st-lanes">
        {LANES.map(lane => {
          const rows = (posts ?? []).filter(post => lane.statuses.includes(post.status))
          if (rows.length === 0 && lane.title === 'Needs you') return null
          return (
            <section key={lane.title} className="st-lane" aria-label={lane.title}>
              <header><h2>{lane.title}<span>{rows.length}</span></h2><p>{lane.hint}</p></header>
              {rows.length === 0 && <p className="st-lane-empty">Nothing here.</p>}
              {rows.map(post => <Card key={post.id} post={post} onDelete={onDelete} />)}
            </section>
          )
        })}
      </div>
      {cancelled.length > 0 && (
        <details className="st-cancelled">
          <summary>Cancelled posts ({cancelled.length})</summary>
          <div className="st-cancelled-rows">{cancelled.map(post => <Card key={post.id} post={post} onDelete={onDelete} />)}</div>
        </details>
      )}
    </div>
  )
}
