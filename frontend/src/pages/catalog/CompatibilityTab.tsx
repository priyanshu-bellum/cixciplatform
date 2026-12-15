import React, { useState, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Table from '@mui/material/Table'
import TableHead from '@mui/material/TableHead'
import TableBody from '@mui/material/TableBody'
import TableRow from '@mui/material/TableRow'
import TableCell from '@mui/material/TableCell'
import Skeleton from '@mui/material/Skeleton'
import Button from '@mui/material/Button'
import ShoppingBagIcon from '@mui/icons-material/ShoppingBag'
import Paper from '@mui/material/Paper'
import RefreshIcon from '@mui/icons-material/Refresh'
import InventoryIcon from '@mui/icons-material/Inventory2Outlined'
import api from '../../lib/apiClient'
import { getImageUrl, formatCurrency } from '../../lib/formatters'
import { SERVER_PAGE_SIZE } from './constants'
import { useCatalogFilters } from './hooks/useCatalogFilters'
import { useUrlPage } from './hooks/useUrlPage'
import { useCatalogBrandOptions } from './hooks/useCatalogBrandOptions'
import { useDebouncedValue } from '../../hooks/useDebouncedValue'
import ProductCard, { ProductCardSkeleton, ProductResultsSkeleton } from './ProductCard'
import { marginText, profitText } from './profitEstimate'
import ProductFilterBar from './ProductFilterBar'
import { Pagination } from '../../components/Pagination'
import StatusChip from '../../components/data-display/StatusChip'
import ExportDialog from './dialogs/ExportDialog'
import type { ProductsPageResponse } from './types'

// Rounded surface shared by the table view
const tableWrapSx = { overflowX: 'auto', bgcolor: 'background.paper', border: 1, borderColor: 'divider', borderRadius: '20px' }

interface CompatibilityTabProps {
  user: any
  onManageProduct: (p: any) => void
  onQuickView?: (p: any) => void
  projection: any
  refreshProjection: () => void
  isProjectionLoading: boolean
  allowedCategories: string[]
  allowedBrands: string[]
  allowedColors: string[]
}

export default function CompatibilityTab({
  user,
  onManageProduct,
  onQuickView,
  projection,
  refreshProjection,
  isProjectionLoading,
  allowedCategories,
  allowedBrands,
  allowedColors,
}: CompatibilityTabProps) {
  const navigate = useNavigate()
  const filters = useCatalogFilters('compat')
  const scopedBrands = useCatalogBrandOptions(user, filters.filterDeviceId, true)
  const debouncedSearch = useDebouncedValue(filters.search, 400)

  const [viewMode, setViewMode] = useState<'grid' | 'table'>('grid')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [showExportModal, setShowExportModal] = useState(false)
  const [refreshingProj, setRefreshingProj] = useState(false)

  const activeDeviceId = useMemo(() => {
    if (!filters.filterDeviceId) return null
    const ids = filters.filterDeviceId.split(',').filter(Boolean)
    return ids.length === 1 ? ids[0] : null
  }, [filters.filterDeviceId])

  // Added products (for the one filtered device, otherwise for any device), including those still
  // waiting in an add job, so a card never offers "Add Product" for them.
  const { data: addedData, refetch: refetchAdded } = useQuery<{ product_ids: string[] }>({
    queryKey: ['buyer-added-products', activeDeviceId],
    queryFn: () => api.get('/catalog/export-jobs/added_products/', {
      params: { device_id: activeDeviceId || undefined },
    }).then(r => r.data),
  })

  // Added just now: the add job finishes in the background, the products show as added at once.
  const [justAdded, setJustAdded] = useState<Set<string>>(() => new Set())
  const exportedProductIds = useMemo(
    () => new Set<string>([...(addedData?.product_ids || []), ...justAdded]),
    [addedData, justAdded])

  // Page number lives in the URL; new filters or a recalculated projection go back to page 1.
  const [serverPage, setServerPage] = useUrlPage('compat_page', JSON.stringify([
    debouncedSearch, filters.filterCategories, filters.filterBrands,
    filters.filterColors, filters.filterDeviceId, filters.filterMsrps, filters.filterWholesaleRanges,
    filters.filterMapPrice, projection?.last_recalculated_at ?? null,
  ]))

  const productsFilterParams = useMemo(() => ({
    search: debouncedSearch || undefined,
    device_id: filters.filterDeviceId || undefined,
    product_category: filters.filterCategories.length ? filters.filterCategories.join(',') : undefined,
    brand: filters.filterBrands.length ? filters.filterBrands.join(',') : undefined,
    color: filters.filterColors.length ? filters.filterColors.join(',') : undefined,
    msrp_range: filters.filterMsrps.length ? filters.filterMsrps.join(',') : undefined,
    wholesale_range: filters.filterWholesaleRanges.length ? filters.filterWholesaleRanges.join(',') : undefined,
    has_map_price: filters.filterMapPrice === 'has' ? 'true' : filters.filterMapPrice === 'missing' ? 'false' : undefined,
    projection_scope: true,
  }), [debouncedSearch, filters.filterDeviceId, filters.filterCategories, filters.filterBrands,
    filters.filterColors, filters.filterMsrps, filters.filterWholesaleRanges, filters.filterMapPrice])

  const { data: productsPage, isLoading, isPlaceholderData } = useQuery<ProductsPageResponse>({
    queryKey: ['products', 'projection', debouncedSearch, filters.filterDeviceId,
      filters.filterCategories, filters.filterBrands, filters.filterColors, filters.filterMsrps,
      filters.filterWholesaleRanges, filters.filterMapPrice, projection?.last_recalculated_at, serverPage],
    queryFn: () => api.get('/catalog/products/', {
      params: { ...productsFilterParams, page: serverPage, page_size: SERVER_PAGE_SIZE },
    }).then(r => r.data),
    enabled: !!projection,
    placeholderData: (previous: any) => previous,
  })

  const { data: portfolio } = useQuery({
    queryKey: ['my-devices'],
    queryFn: () => api.get('/devices/portfolio/my_devices/').then(r => r.data).catch(() => []),
  })

  const products = useMemo(() => {
    if (!productsPage) return []
    return Array.isArray(productsPage) ? productsPage : (productsPage.results ?? [])
  }, [productsPage])

  const totalProducts = (productsPage as any)?.count ?? products.length
  const totalPages = Math.max(1, Math.ceil(totalProducts / SERVER_PAGE_SIZE))

  const brandsList = useMemo(() => {
    if (user?.company_type === 'buyer' && !user?.is_cixci_admin) return scopedBrands.data?.brands ?? []
    const unique = new Set<string>()
    allowedBrands.forEach(b => { if (b) unique.add(b) })
    scopedBrands.data?.brands?.forEach(b => { if (b) unique.add(b) })
    products.forEach((p: any) => { if (p.brand) unique.add(p.brand) })
    return Array.from(unique).sort()
  }, [allowedBrands, products, user?.company_type, user?.is_cixci_admin, scopedBrands.data])

  const portfolioDeviceCount = useMemo(() => {
    if (!Array.isArray(portfolio)) return 0
    const ids = new Set<string>()
    portfolio.forEach((ref: any) => {
      if (ref?.active_flag && ref?.device) ids.add(ref.device)
    })
    return ids.size
  }, [portfolio])

  const fetchMatchingIds = async (): Promise<string[]> => {
    try {
      const res = await api.get('/catalog/products/ids/', { params: productsFilterParams })
      return res.data?.ids ?? []
    } catch { return [] }
  }

  const handleRefreshProjection = async () => {
    setRefreshingProj(true)
    try {
      await api.post('/catalog/my-projection/refresh/')
      await refreshProjection()
    } catch { /* ignored on purpose */ } finally {
      setRefreshingProj(false)
    }
  }

  const handlePageChange = (page: number) => {
    setServerPage(page)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const filterDeviceIds = useMemo(() => filters.filterDeviceId.split(',').filter(Boolean), [filters.filterDeviceId])
  // Active portfolio devices, one each, for the Add Products device choice.
  const portfolioDevices = useMemo(() => {
    const rows = Array.isArray(portfolio) ? portfolio as { device: string; device_name?: string; active_flag?: boolean }[] : []
    const seen = new Map<string, string>()
    rows.forEach(ref => { if (ref.active_flag && ref.device && !seen.has(ref.device)) seen.set(ref.device, ref.device_name || 'Device') })
    return [...seen].map(([device_id, name]) => ({ device_id, name })).sort((a, b) => a.name.localeCompare(b.name))
  }, [portfolio])

  const filteredDeviceName = useMemo(() => {
    if (!filters.filterDeviceId || !Array.isArray(portfolio)) return null
    const deviceIds = filters.filterDeviceId.split(',').filter(Boolean)
    if (deviceIds.length !== 1) return null
    const ref = portfolio.find((r: any) => r.device === deviceIds[0])
    return ref?.device_name || null
  }, [filters.filterDeviceId, portfolio])

  const allChecked = products.length > 0 && products.every((p: any) => selectedIds.includes(p.id))
  const someChecked = !allChecked && products.some((p: any) => selectedIds.includes(p.id))

  const compatEmptyState = filters.hasActiveFilters
    ? { title: 'No compatible products match your filters', hint: 'Clear the filters to see all compatible accessories.' }
    : portfolioDeviceCount === 0
      ? { title: 'No devices in your portfolio yet', hint: 'Add devices in My Devices to see accessories that fit them.' }
      : { title: 'No compatible accessories yet', hint: `No accessories in the catalog are mapped to your ${portfolioDeviceCount} portfolio device${portfolioDeviceCount === 1 ? '' : 's'} yet.` }

  if (isProjectionLoading) {
    return (
      <Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
          <Skeleton variant="text" width={180} sx={{ fontSize: 12 }} />
          <Skeleton variant="rounded" width={90} height={30} sx={{ borderRadius: 1 }} />
        </Box>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(264px, 1fr))', gap: 2 }}>
          {Array.from({ length: 8 }).map((_, i) => (
            <ProductCardSkeleton key={i} />
          ))}
        </Box>
      </Box>
    )
  }

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
        {projection && (
          <Typography variant="caption" color="text.secondary">
            Last updated: {projection.last_recalculated_at ? new Date(projection.last_recalculated_at).toLocaleString() : 'Never'}
          </Typography>
        )}
        <Button
          size="small"
          variant="outlined"
          startIcon={<RefreshIcon />}
          onClick={handleRefreshProjection}
          disabled={refreshingProj}
        >
          {refreshingProj ? 'Refreshing…' : 'Refresh'}
        </Button>
      </Box>

      {totalProducts > 0 && (
        <Paper
          variant="outlined"
          sx={{
            mb: 2,
            px: 2.5,
            py: 1.5,
            display: 'flex',
            alignItems: 'center',
            gap: 1.5,
            borderRadius: '20px',
            bgcolor: 'action.hover',
          }}
        >
          <InventoryIcon sx={{ fontSize: 22, color: 'primary.main' }} />
          <Box>
            <Typography variant="subtitle2" sx={{ fontWeight: 700, lineHeight: 1.3 }}>
              Total Compatible Accessories: {totalProducts}
            </Typography>
            {filteredDeviceName && (
              <Typography variant="caption" color="text.secondary">
                Showing accessories for {filteredDeviceName}
              </Typography>
            )}
          </Box>
        </Paper>
      )}

      <ProductFilterBar
        filters={filters}
        user={user}
        portfolio={portfolio}
        allowedCategories={allowedCategories}
        allowedBrands={allowedBrands}
        allowedColors={allowedColors}
        brandsList={brandsList}
        selectedCount={selectedIds.length}
        onSelectAll={async (e) => {
          if (e.target.checked) {
            const allIds = await fetchMatchingIds()
            setSelectedIds(allIds)
          } else {
            setSelectedIds([])
          }
        }}
        onClearSelection={() => setSelectedIds([])}
        onExportSelection={() => setShowExportModal(true)}
        showSelectAll
        allChecked={allChecked}
        someChecked={someChecked}
        totalProducts={totalProducts}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
      />

      {isLoading || isPlaceholderData ? (
        <ProductResultsSkeleton viewMode={viewMode} />
      ) : products.length === 0 ? (
        <Box sx={{ textAlign: 'center', py: 8, px: 2, border: '1px dashed', borderColor: 'divider', borderRadius: '20px' }}>
          <ShoppingBagIcon sx={{ fontSize: 48, color: 'text.disabled', mb: 2 }} />
          <Typography variant="h6" color="text.secondary">{compatEmptyState.title}</Typography>
          <Typography variant="body2" color="text.secondary">{compatEmptyState.hint}</Typography>
          {portfolioDeviceCount === 0 && !filters.hasActiveFilters && (
            <Button variant="contained" size="small" sx={{ mt: 2 }} onClick={() => navigate('/devices')}>
              Go to My Devices
            </Button>
          )}
        </Box>
      ) : viewMode === 'grid' ? (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(264px, 1fr))', gap: 2 }}>
          {products.map((p: any) => (
            <ProductCard
              key={p.id}
              product={p}
              user={user}
              onClick={() => onManageProduct(p)}
              onQuickView={onQuickView ? () => onQuickView(p) : undefined}
              isSelected={selectedIds.includes(p.id)}
              onToggleSelect={() => {
                setSelectedIds(prev =>
                  prev.includes(p.id) ? prev.filter(x => x !== p.id) : [...prev, p.id]
                )
              }}
              showCheckbox
              exportedProductIds={exportedProductIds}
            />
          ))}
        </Box>
      ) : (
        <Box sx={{ ...tableWrapSx }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ width: 60 }}>Image</TableCell>
                <TableCell>Name</TableCell>
                <TableCell>SKU</TableCell>
                <TableCell>Brand</TableCell>
                <TableCell>Category</TableCell>
                <TableCell align="right">MSRP</TableCell>
                <TableCell align="right">Wholesale</TableCell>
                <TableCell align="right" title="Estimated at MSRP">Est. Profit / Unit</TableCell>
                <TableCell align="right" title="Estimated at MSRP">Est. Margin</TableCell>
                <TableCell>Status</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {products.map((p: any) => (
                <TableRow key={p.id} hover sx={{ cursor: 'pointer' }} onClick={() => onManageProduct(p)}>
                  <TableCell>
                    {p.primary_image_url ? (
                      <img src={getImageUrl(p.primary_image_url, 200)} alt={p.name} style={{ width: 40, height: 40, objectFit: 'contain', borderRadius: 4 }} />
                    ) : (
                      <Box sx={{ width: 40, height: 40, bgcolor: 'action.hover', borderRadius: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                        <ShoppingBagIcon sx={{ fontSize: 18, color: 'text.disabled' }} />
                      </Box>
                    )}
                  </TableCell>
                  <TableCell>
                    <Typography variant="body2" noWrap sx={{ maxWidth: 250 }}>{p.name}</Typography>
                    {(exportedProductIds.has(String(p.id)) || !!p.exported_date) && (
                      <Typography variant="caption" sx={{ color: 'success.main', fontWeight: 600 }}>Product Added</Typography>
                    )}
                  </TableCell>
                  <TableCell><Typography variant="caption" sx={{ fontFamily: 'monospace' }}>{p.sku}</Typography></TableCell>
                  <TableCell>{p.brand}</TableCell>
                  <TableCell>{p.product_category || '—'}</TableCell>
                  <TableCell align="right">{formatCurrency(p.msrp || 0, p.vendor_wholesale_price_currency)}</TableCell>
                  <TableCell align="right">{formatCurrency(p.buyer_wholesale_price ?? p.vendor_wholesale_price_amount ?? 0, p.vendor_wholesale_price_currency)}</TableCell>
                  <TableCell align="right" title={p.estimated_profit?.reason || undefined}>{profitText(p.estimated_profit, p.vendor_wholesale_price_currency)}</TableCell>
                  <TableCell align="right" title={p.estimated_profit?.reason || undefined}>{marginText(p.estimated_profit)}</TableCell>
                  <TableCell><StatusChip status={p.status ?? 'unknown'} size="small" /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      )}

      <Pagination
        currentPage={serverPage}
        totalPages={totalPages}
        totalItems={totalProducts}
        pageSize={SERVER_PAGE_SIZE}
        onPageChange={handlePageChange}
        itemName="products"
      />

      <ExportDialog
        key={showExportModal ? `open-${filters.filterDeviceId}` : 'closed'}
        open={showExportModal}
        onClose={() => setShowExportModal(false)}
        onExported={(addedIds) => {
          setJustAdded(prev => new Set([...prev, ...addedIds]))
          refetchAdded()
          setSelectedIds([])
          setShowExportModal(false)
        }}
        selectedProductIds={selectedIds}
        tab="projection"
        user={user}
        deviceIds={filterDeviceIds}
        devices={portfolioDevices}
      />
    </Box>
  )
}
