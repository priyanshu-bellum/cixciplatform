// The design as a short video: choose how it moves and how long, watch it, then make the MP4.
// The video is made in this browser; nothing is sent anywhere until it is saved.
import { useEffect, useMemo, useRef, useState } from 'react'
import { resizeDoc } from './engine'
import type { Doc, ImageSource } from './engine'
import { LENGTHS, MOTIONS, drawMotion, isMotion } from './motion'
import type { MotionKey } from './motion'
import { FPS, canMakeVideo, makeVideo, videoSize } from './video'
import type { MadeVideo } from './video'
import { Button, Modal, Segmented } from '../ui'

export interface SavedMotion { video: MadeVideo; doc: Doc }

const STORY = { w: 1080, h: 1920 }

export default function VideoMaker({ doc, images, name, saving, onSave, onClose }: {
  doc: Doc; images: ImageSource; name: string; saving: boolean
  onSave: (made: SavedMotion, thenPost: boolean) => void; onClose: () => void
}) {
  const before = doc.motion
  const [motion, setMotion] = useState<MotionKey>(isMotion(before?.key) ? before.key : 'rise')
  const [seconds, setSeconds] = useState(before && LENGTHS.includes(before.seconds) ? before.seconds : LENGTHS[0])
  const isStory = doc.w === STORY.w && doc.h === STORY.h
  const [shape, setShape] = useState<'same' | 'story'>('same')
  const [able, setAble] = useState<boolean | null>(null)
  const [share, setShare] = useState<number | null>(null)   // 0..1 while the video is being made
  const [made, setMade] = useState<{ video: MadeVideo; url: string } | null>(null)
  const [problem, setProblem] = useState('')
  const stop = useRef(false)
  const canvas = useRef<HTMLCanvasElement>(null)

  const frame = useMemo(() => ({ ...(shape === 'story' && !isStory ? resizeDoc(doc, STORY.w, STORY.h) : doc), motion: { key: motion, seconds } }), [doc, shape, isStory, motion, seconds])
  const size = videoSize(frame)

  useEffect(() => {
    let live = true
    void canMakeVideo(frame).then(value => { if (live) setAble(value) })
    return () => { live = false }
  }, [frame])

  // Leaving the window stops a video that is still being made.
  useEffect(() => () => { stop.current = true }, [])
  useEffect(() => () => { if (made) URL.revokeObjectURL(made.url) }, [made])

  // The preview plays the motion over and over, resting on the finished design before it starts again.
  useEffect(() => {
    const node = canvas.current
    const ctx = node?.getContext('2d')
    if (!node || !ctx || made || share !== null) return
    const fit = Math.min(300 / frame.w, 400 / frame.h)
    const ratio = Math.min(2, window.devicePixelRatio || 1)
    node.width = Math.round(frame.w * fit * ratio)
    node.height = Math.round(frame.h * fit * ratio)
    node.style.width = `${Math.round(frame.w * fit)}px`
    node.style.height = `${Math.round(frame.h * fit)}px`
    const started = performance.now()
    let id = 0
    const paint = (now: number) => {
      const t = Math.min(((now - started) / 1000) % (seconds + 0.8), seconds - 1 / FPS)
      ctx.setTransform(fit * ratio, 0, 0, fit * ratio, 0, 0)
      drawMotion(ctx, frame, images, motion, t, seconds)
      id = requestAnimationFrame(paint)
    }
    id = requestAnimationFrame(paint)
    return () => cancelAnimationFrame(id)
  }, [frame, images, motion, seconds, made, share])

  const make = async () => {
    stop.current = false
    setProblem('')
    setShare(0)
    try {
      const video = await makeVideo({ doc: frame, images, motion, seconds, onProgress: setShare, stopped: () => stop.current })
      setMade({ video, url: URL.createObjectURL(video.blob) })
    } catch (error) {
      if (!(error instanceof DOMException && error.name === 'AbortError')) setProblem(error instanceof Error ? error.message : 'The video could not be made.')
    } finally {
      setShare(null)
    }
  }

  const download = () => {
    if (!made) return
    const link = document.createElement('a')
    link.href = made.url
    link.download = `${(name.trim() || 'video').replace(/[^\w-]+/g, '-')}.mp4`
    link.click()
  }

  const making = share !== null
  return (
    <Modal title="Make a video" wide onClose={onClose} actions={
      made ? (
        <>
          <Button tone="quiet" onClick={() => setMade(null)} disabled={saving}>Change the motion</Button>
          <Button onClick={download}>Download</Button>
          <Button busy={saving} onClick={() => onSave({ video: made.video, doc: frame }, false)}>Save video</Button>
          <Button tone="primary" busy={saving} onClick={() => onSave({ video: made.video, doc: frame }, true)}>Save and write the post</Button>
        </>
      ) : making ? (
        <Button onClick={() => { stop.current = true }}>Stop</Button>
      ) : (
        <Button tone="primary" disabled={able === false} onClick={() => void make()}>Make the video</Button>
      )
    }>
      <div className="st-video">
        <div className="st-video-stage">
          {made
            ? <video src={made.url} controls loop muted autoPlay playsInline style={{ aspectRatio: `${made.video.w} / ${made.video.h}` }} />
            : <canvas ref={canvas} />}
          {making && (
            <div className="st-video-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((share ?? 0) * 100)}>
              <i style={{ transform: `scaleX(${share ?? 0})` }} />
              <span>Making the video, {Math.round((share ?? 0) * 100)}%</span>
            </div>
          )}
        </div>
        <div className="st-video-side">
          <fieldset className="st-video-motions" disabled={making || !!made}>
            <legend>How it moves</legend>
            {MOTIONS.map(item => (
              <button key={item.key} type="button" className={item.key === motion ? 'is-on' : ''} aria-pressed={item.key === motion} onClick={() => setMotion(item.key)}>
                <b>{item.label}</b><span>{item.hint}</span>
              </button>
            ))}
          </fieldset>
          {!making && !made && (
            <>
              <div className="st-video-row">
                <span>Length</span>
                <Segmented label="Length" value={String(seconds)} onChange={value => setSeconds(Number(value))}
                  options={LENGTHS.map(value => ({ value: String(value), label: `${value} seconds` }))} />
              </div>
              {!isStory && (
                <div className="st-video-row">
                  <span>Frame</span>
                  <Segmented label="Frame" value={shape} onChange={setShape}
                    options={[{ value: 'same', label: `As designed, ${doc.w} × ${doc.h}` }, { value: 'story', label: 'Full screen, 9:16' }]} />
                </div>
              )}
            </>
          )}
          <p className="st-muted">MP4, {size.w} × {size.h}, {seconds} seconds, no sound. {shape === 'story' && !isStory ? 'The design is fitted to the tall frame; for full control, set the size to Story in the editor first. ' : ''}Reels and Shorts play full screen, so 9:16 suits them best.</p>
          {able === false && <p className="st-alert">This browser cannot make videos. Use a current Chrome, Edge or Safari.</p>}
          {problem && <p className="st-alert">{problem}</p>}
        </div>
      </div>
    </Modal>
  )
}
