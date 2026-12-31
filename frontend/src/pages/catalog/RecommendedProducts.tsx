import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import api from '../../lib/apiClient'
import ProductCard from './ProductCard'
import { ScrollRow } from './RelatedProducts'

// Suggestions for a buyer, from its own devices and what it has added so far. The API returns
// only products the buyer may see and has not added.
const SECTIONS: { key: 'gaps' | 'fresh'; title: string; hint: string }[] = [
  { key: 'gaps', title: 'Categories you have not added yet', hint: 'These fit your devices, and you have nothing from their category so far.' },
  { key: 'fresh', title: 'More for the categories you sell', hint: 'Not added yet, newest first, brands in turn.' },
]

interface RecommendedProductsProps {
  user: any
  onOpen: (product: any) => void
  onQuickView?: (product: any) => void
  selectedIds: string[]
  onToggleSelect: (product: any) => void
}

export default function RecommendedProducts({ user, onOpen, onQuickView, selectedIds, onToggleSelect }: RecommendedProductsProps) {
  const { data } = useQuery<Record<string, any[]>>({
    queryKey: ['products', 'recommended'],
    queryFn: () => api.get('/catalog/products/recommended/').then(r => r.data),
    staleTime: 5 * 60_000,
  })
  const sections = SECTIONS.filter(section => (data?.[section.key] || []).length > 0)
  // Nothing to suggest (or still loading): the list below is the page.
  if (!sections.length) return null

  return (
    <Box component="section" aria-label="Recommended for you" sx={{ mb: 3, display: 'flex', flexDirection: 'column', gap: 2.5 }}>
      {sections.map(section => (
        <Box key={section.key}>
          <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, flexWrap: 'wrap', mb: 1.5 }}>
            <Typography component="h3" sx={{ fontWeight: 650, fontSize: 16 }}>{section.title}</Typography>
            <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{section.hint}</Typography>
          </Box>
          <ScrollRow>
            {(data?.[section.key] || []).map(product => (
              <ProductCard key={product.id} product={product} user={user}
                onClick={() => onOpen(product)} onQuickView={onQuickView ? () => onQuickView(product) : undefined}
                showCheckbox isSelected={selectedIds.includes(String(product.id))}
                onToggleSelect={() => onToggleSelect(product)} />
            ))}
          </ScrollRow>
        </Box>
      ))}
      {/* The full list starts here; without a name it reads as one more row of suggestions. */}
      <Typography component="h3" sx={{ fontWeight: 650, fontSize: 16, mb: -1 }}>Everything that fits your devices</Typography>
    </Box>
  )
}
