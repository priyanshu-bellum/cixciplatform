import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import IconButton from '@mui/material/IconButton'
import Typography from '@mui/material/Typography'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import api from '../../lib/apiClient'
import ProductCard, { ProductCardSkeleton } from './ProductCard'
import type { BuyerAdder } from './hooks/useBuyerAddProduct'

// Sections under the product page (TASK-085). The API returns only products the user may see.
const SECTIONS: { key: 'variants' | 'same_devices' | 'same_category'; title: string; hint: string }[] = [
  { key: 'variants', title: 'Other colors and versions', hint: 'The same product in another color or pack.' },
  { key: 'same_devices', title: 'Fits the same devices', hint: 'Other accessories for the devices this product fits.' },
  { key: 'same_category', title: 'Similar products', hint: 'The same category, for the same devices.' },
]

const rowSx = {
  display: 'grid', gridAutoFlow: 'column', gridAutoColumns: { xs: '78%', sm: '264px' }, gap: 2,
  overflowX: 'auto', pb: 1.5, scrollSnapType: 'x mandatory', WebkitOverflowScrolling: 'touch',
  '& > *': { scrollSnapAlign: 'start' },
}

/**
 * A sideways row with previous/next buttons for mouse users (a vertical wheel does not scroll a row
 * sideways, and taking the wheel over would stop the page from scrolling past the row). Touch, trackpad
 * and Shift+wheel scroll the row as before; the buttons show only when there is more to see that way.
 */
export function ScrollRow({ children }: { children: ReactNode }) {
  const rowRef = useRef<HTMLDivElement>(null)
  const [edges, setEdges] = useState({ left: false, right: false })
  const measure = useCallback(() => {
    const row = rowRef.current
    if (!row) return
    const left = row.scrollLeft > 4
    const right = row.scrollLeft + row.clientWidth < row.scrollWidth - 4
    setEdges(prev => (prev.left === left && prev.right === right ? prev : { left, right }))
  }, [])
  useEffect(() => {
    const row = rowRef.current
    if (!row) return
    const observer = new ResizeObserver(measure)
    observer.observe(row)
    return () => observer.disconnect()
  }, [measure])
  const page = (direction: -1 | 1) => {
    const row = rowRef.current
    if (row) row.scrollBy({ left: direction * row.clientWidth * 0.85, behavior: 'smooth' })
  }
  const button = (direction: -1 | 1) => (
    <IconButton
      aria-label={direction < 0 ? 'Show previous products' : 'Show more products'}
      onClick={() => page(direction)}
      sx={{
        display: { xs: 'none', sm: 'inline-flex' },
        position: 'absolute', top: '40%', transform: 'translateY(-50%)', zIndex: 2,
        [direction < 0 ? 'left' : 'right']: -14,
        bgcolor: 'background.paper', border: 1, borderColor: 'divider', boxShadow: 2,
        '&:hover': { bgcolor: 'background.paper' },
      }}
    >
      {direction < 0 ? <ChevronLeftIcon /> : <ChevronRightIcon />}
    </IconButton>
  )
  return (
    <Box sx={{ position: 'relative' }}>
      {edges.left && button(-1)}
      <Box ref={rowRef} onScroll={measure} sx={rowSx}>{children}</Box>
      {edges.right && button(1)}
    </Box>
  )
}

interface RelatedProductsProps {
  productId: string
  user: any
  onOpen: (product: any) => void
  onQuickView: (product: any) => void
  /** Buyers: each card puts its product in the selection drawer. */
  adder?: BuyerAdder
}

export default function RelatedProducts({ productId, user, onOpen, onQuickView, adder }: RelatedProductsProps) {
  const { data, isLoading } = useQuery<Record<string, any[]>>({
    queryKey: ['product-related', productId],
    queryFn: () => api.get(`/catalog/products/${productId}/related/`).then(r => r.data),
    staleTime: 60_000,
  })

  if (isLoading) {
    return (
      <Box sx={{ mt: 4 }}>
        <Typography sx={{ fontWeight: 650, fontSize: 16, mb: 1.5 }}>Related products</Typography>
        <Box sx={rowSx}>{Array.from({ length: 4 }).map((_, i) => <ProductCardSkeleton key={i} />)}</Box>
      </Box>
    )
  }

  const sections = SECTIONS.filter(section => (data?.[section.key] || []).length > 0)
  const addedIds = new Set(adder ? Object.values(data || {}).flat().filter(p => adder.isAdded(p)).map(p => String(p.id)) : [])
  if (!sections.length) return null

  return (
    <Box sx={{ mt: 4, display: 'flex', flexDirection: 'column', gap: 3.5 }}>
      {sections.map(section => (
        <Box key={section.key} component="section" aria-label={section.title}>
          <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
            <Typography component="h3" sx={{ fontWeight: 650, fontSize: 16 }}>{section.title}</Typography>
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{section.hint}</Typography>
          </Box>
          <ScrollRow>
            {(data?.[section.key] || []).map(product => (
              <ProductCard key={product.id} product={product} user={user}
                onClick={() => onOpen(product)} onQuickView={() => onQuickView(product)}
                showCheckbox={!!adder} exportedProductIds={addedIds}
                isSelected={!!adder?.isSelected(product.id)}
                onToggleSelect={adder ? () => adder.add(product.id) : undefined} />
            ))}
          </ScrollRow>
        </Box>
      ))}
    </Box>
  )
}
