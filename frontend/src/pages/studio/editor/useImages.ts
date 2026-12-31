import { useCallback, useEffect, useState } from 'react'
import { loadStudioImage, studioImageNow } from '../api'

/** Loads the images a document uses; ``get`` returns one once it is ready, ``tick`` changes when any arrives.
 *  A picture fetched earlier (by another view, or ahead of the click) is there on the first render. */
export function useImages(mediaIds: string[]) {
  const [tick, setTick] = useState(0)
  const key = mediaIds.join(',')

  useEffect(() => {
    let alive = true
    for (const id of key ? key.split(',') : []) {
      if (studioImageNow(id)) continue
      loadStudioImage(id).then(() => {
        if (alive) setTick(value => value + 1)
      }).catch(() => undefined)
    }
    return () => { alive = false }
  }, [key])

  const get = useCallback((id: string) => studioImageNow(id), [])
  return { get, tick }
}
