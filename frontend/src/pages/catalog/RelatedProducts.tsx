import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import api from '../../lib/apiClient'
import ProductCard, { ProductCardSkeleton } from './ProductCard'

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

interface RelatedProductsProps {
  productId: string
  user: any
  onOpen: (product: any) => void
  onQuickView: (product: any) => void
}

export default function RelatedProducts({ productId, user, onOpen, onQuickView }: RelatedProductsProps) {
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
  if (!sections.length) return null

  return (
    <Box sx={{ mt: 4, display: 'flex', flexDirection: 'column', gap: 3.5 }}>
      {sections.map(section => (
        <Box key={section.key} component="section" aria-label={section.title}>
          <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
            <Typography component="h3" sx={{ fontWeight: 650, fontSize: 16 }}>{section.title}</Typography>
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{section.hint}</Typography>
          </Box>
          <Box sx={rowSx}>
            {(data?.[section.key] || []).map(product => (
              <ProductCard key={product.id} product={product} user={user}
                onClick={() => onOpen(product)} onQuickView={() => onQuickView(product)} />
            ))}
          </Box>
        </Box>
      ))}
    </Box>
  )
}
