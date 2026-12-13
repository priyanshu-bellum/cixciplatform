import { useCallback, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'

/**
 * List page number kept in the URL (e.g. ?all_page=3), so going back from a product page
 * returns to the same page. It goes back to page 1 when `resetKey` changes (new filters),
 * but not when the list first mounts.
 */
export function useUrlPage(key: string, resetKey: string): [number, (page: number) => void] {
  const [searchParams, setSearchParams] = useSearchParams()
  const page = Math.max(1, Number(searchParams.get(key)) || 1)
  const setPage = useCallback((next: number) => {
    setSearchParams(prev => {
      const params = new URLSearchParams(prev)
      if (next > 1) params.set(key, String(next)); else params.delete(key)
      return params
    }, { replace: true })
  }, [key, setSearchParams])

  const lastKey = useRef(resetKey)
  useEffect(() => {
    if (lastKey.current === resetKey) return
    lastKey.current = resetKey
    setPage(1)
  }, [resetKey, setPage])

  return [page, setPage]
}
