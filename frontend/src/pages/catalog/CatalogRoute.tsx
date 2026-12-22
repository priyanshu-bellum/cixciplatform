import { useAuthStore } from '../../stores/authStore'
import CatalogPage from './CatalogPage'
import BuyerSelectionProvider from './selection/BuyerSelectionProvider'

/** The buyer's selection is held here, so it lasts across the catalog and its product pages. */
export default function CatalogRoute() {
  const { user } = useAuthStore()
  return (
    <BuyerSelectionProvider key={user?.id || 'anonymous'} userId={String(user?.id || '')} enabled={user?.company_type === 'buyer'}>
      <CatalogPage />
    </BuyerSelectionProvider>
  )
}
