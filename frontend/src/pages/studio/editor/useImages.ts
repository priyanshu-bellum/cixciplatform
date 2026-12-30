import { useCallback, useEffect, useRef, useState } from 'react'
import { loadStudioImage } from '../api'

/** Loads the images a document uses; ``get`` returns one once it is ready, ``tick`` changes when any arrives. */
export function useImages(mediaIds: string[]) {
  const loaded = useRef(new Map<string, HTMLImageElement>())
  const [tick, setTick] = useState(0)
  const key = mediaIds.join(',')

  useEffect(() => {
    let alive = true
    for (const id of key ? key.split(',') : []) {
      if (loaded.current.has(id)) continue
      loadStudioImage(id).then(image => {
        loaded.current.set(id, image)
        if (alive) setTick(value => value + 1)
      }).catch(() => undefined)
    }
    return () => { alive = false }
  }, [key])

  const get = useCallback((id: string) => loaded.current.get(id), [])
  return { get, tick }
}
