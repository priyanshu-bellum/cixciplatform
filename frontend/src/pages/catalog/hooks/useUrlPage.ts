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
    // From the address bar: the render's params may predate a filter chosen in the same click (React Router 7
    // transitions), and replacing with them dropped that filter (client: category lost after a product page).
    const params = new URLSearchParams(window.location.search)
    if (next > 1) params.set(key, String(next)); else params.delete(key)
    setSearchParams(params, { replace: true })
  }, [key, setSearchParams])

  const lastKey = useRef(resetKey)
  useEffect(() => {
    if (lastKey.current === resetKey) return
    lastKey.current = resetKey
    setPage(1)
  }, [resetKey, setPage])

  return [page, setPage]
}
