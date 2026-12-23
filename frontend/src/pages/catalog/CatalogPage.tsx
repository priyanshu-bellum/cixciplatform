import React, { useState, useMemo, useEffect } from 'react'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient, useMutation } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Alert from '@mui/material/Alert'
import AlertTitle from '@mui/material/AlertTitle'
import Chip from '@mui/material/Chip'
import Collapse from '@mui/material/Collapse'
import IconButton from '@mui/material/IconButton'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import Button from '@mui/material/Button'
import Typography from '@mui/material/Typography'
import Skeleton from '@mui/material/Skeleton'
import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import AddIcon from '@mui/icons-material/Add'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import SettingsIcon from '@mui/icons-material/Settings'
import ImageIcon from '@mui/icons-material/Image'
import RuleIcon from '@mui/icons-material/Rule'
import CloseIcon from '@mui/icons-material/Close'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import api from '../../lib/apiClient'
import { useAuthStore } from '../../stores/authStore'
import { useConfirmDialog } from '../../hooks/useConfirmDialog'
import ConfirmDialog from '../../components/feedback/ConfirmDialog'

import AllProductsTab from './AllProductsTab'
import CompatibilityTab from './CompatibilityTab'
import ExportJobsTab from './ExportJobsTab'
import VendorImportReviewTab from './VendorImportReviewTab'
import ProductFormDialog from './dialogs/ProductFormDialog'
import ManageProductDialog from './dialogs/ManageProductDialog'
import RelatedProducts from './RelatedProducts'
import BuyerAddButton from './BuyerAddButton'
import BuyerSelectionDrawer from './selection/BuyerSelectionDrawer'
import { lastCatalogList, rememberCatalogList } from './catalogMemory'
import { useBuyerAddProduct } from './hooks/useBuyerAddProduct'
import BulkUploadDialog from './dialogs/BulkUploadDialog'
import DropdownManagerDialog from './dialogs/DropdownManagerDialog'
import BatchRevalidateDialog from './dialogs/BatchRevalidateDialog'
import MissingDevicesTab from './MissingDevicesTab'
import VendorAuditTab from './VendorAuditTab'
import WorkBadge, { WorkTabStyles } from '../../components/data-display/WorkBadge'
import { workTabSx } from '../../components/data-display/workTabSx'

// Tab labels and the hero copy shown for the active tab
const TAB_META: Record<string, { label: string; description: string }> = {
  products: { label: 'All Products', description: 'Search and filter accessories by category, brand, color and price.' },
  'api-imports': { label: 'API Import Review', description: 'Review products imported through vendor API connections.' },
  'vendor-audit': { label: 'Vendor Audit', description: 'Audit vendor products, categories and device mappings.' },
  'missing-devices': { label: 'Missing Devices', description: 'Resolve vendor device names that are missing from the Device Catalog.' },
  projection: { label: 'My Compatibility', description: 'Accessories compatible with the devices in your portfolio.' },
  export_jobs: { label: 'Added Products', description: 'Products you have added from the catalog.' },
}

const SCROLL_KEY = 'cixci.catalog.scroll'

function readSavedScroll(): { at?: string; y?: number } | null {
  try { return JSON.parse(sessionStorage.getItem(SCROLL_KEY) || 'null') } catch { return null }
}

export default function CatalogPage() {
  const queryClient = useQueryClient()
  const refreshCatalog = () => {
    void queryClient.invalidateQueries({ queryKey: ['products'] })
    void queryClient.invalidateQueries({ queryKey: ['my-projection'] })
    void queryClient.invalidateQueries({ queryKey: ['compatibility'] })
    void queryClient.invalidateQueries({ queryKey: ['product'] })
    void queryClient.invalidateQueries({ queryKey: ['product-related'] })
  }
  const { user } = useAuthStore()
  const { dialogProps, confirm } = useConfirmDialog()

  const isCixciAdmin = user?.is_cixci_admin || user?.company_type === 'cixci_internal'
  const isVendor = user?.company_type === 'vendor'
  const isBuyer = user?.company_type === 'buyer'
  const [alertsExpanded, setAlertsExpanded] = useState(true)

  const { data: importAlertsData, refetch: refetchAlerts } = useQuery({
    queryKey: ['import-alerts'],
    queryFn: () => api.get('/catalog/import-alerts/').then(r => r.data),
    enabled: isCixciAdmin,
    refetchInterval: 60000,
  })
  const importAlerts: any[] = importAlertsData?.alerts ?? []

  const dismissAlert = useMutation({
    mutationFn: (id: string) => api.post(`/catalog/import-alerts/${id}/dismiss/`),
    onSuccess: () => refetchAlerts(),
  })

  // Tab state — read initial tab from URL (e.g. ?tab=projection from Device Catalog)
  const [searchParams, setSearchParams] = useSearchParams()
  const tabFor = (t: string | null) => {
    if (t === 'my-compatibility' || t === 'projection') return 'projection'
    if (t === 'api-imports' && isCixciAdmin) return 'api-imports'
    if (t === 'vendor-audit' && user?.is_cixci_admin) return 'vendor-audit'
    if (t === 'missing-devices' && isCixciAdmin) return 'missing-devices'
    if (t === 'export_jobs' && isBuyer) return 'export_jobs'
    return 'products'
  }
  const [tab, setTab] = useState<string>(() => tabFor(searchParams.get('tab')))
  const activeTabMeta = TAB_META[tab] ?? TAB_META.products
  // A link to another tab (a notification, the drawer's Added Products) switches it while the catalog is open.
  const tabParam = searchParams.get('tab')
  const [seenTabParam, setSeenTabParam] = useState(tabParam)
  if (tabParam !== seenTabParam) {
    setSeenTabParam(tabParam)
    if (tabParam) setTab(tabFor(tabParam))
  }

  // Modal orchestration
  const [showAddDialog, setShowAddDialog] = useState(false)
  const [showEditDialog, setShowEditDialog] = useState(false)
  const [showManageDialog, setShowManageDialog] = useState(false)
  const [showBulkDialog, setShowBulkDialog] = useState(false)
  const [showDropdownDialog, setShowDropdownDialog] = useState(false)
  const [showBatchRevalidate, setShowBatchRevalidate] = useState(false)
  const [editingProduct, setEditingProduct] = useState<any>(null)
  const [selectedManageProduct, setSelectedManageProduct] = useState<any>(null)
  const [bulkImagesOnly, setBulkImagesOnly] = useState(false)

  // Shared queries
  // Open admin work for the Vendor Audit / Missing Devices tab markers; screens invalidate it after changes.
  const workCounts = useQuery({ queryKey: ['catalog-work-counts'], enabled: !!user?.is_cixci_admin, refetchInterval: 60_000,
    queryFn: async () => (await api.get<{ vendor_audit: { not_imported: number; review: number; draft: number; total: number };
      missing_devices: { missing: number; total: number } }>('/catalog/products/admin-work-counts/')).data })
  const { data: dropdownConfigsData, refetch: refetchDropdownConfigs } = useQuery({
    queryKey: ['dropdown-configs'],
    queryFn: () => api.get('/catalog/dropdown-configs/?paginate=false').then(r => r.data),
  })

  const dropdownConfigs = useMemo(() => {
    return Array.isArray(dropdownConfigsData) ? dropdownConfigsData : (dropdownConfigsData?.results ?? [])
  }, [dropdownConfigsData])

  const allowedCategories: string[] = useMemo(() => {
    const cats = dropdownConfigs.filter((c: any) => c.field_name === 'product_category').map((c: any) => c.value)
    return cats.length > 0 ? cats : [
      'Cases', 'Screen Protection', 'Headphones', 'Speakers',
      'Chargers and Cables', 'Memory', 'Wearable Tech', 'Phone Attachments',
    ]
  }, [dropdownConfigs])

  const allowedColors: string[] = useMemo(() => {
    const cols = dropdownConfigs.filter((c: any) => c.field_name === 'system_color').map((c: any) => c.value)
    return cols.length > 0 ? cols : [
      'Red', 'Orange', 'Yellow', 'Green', 'Blue', 'Purple', 'Pink', 'Brown', 'Black', 'White', 'Silver', 'Multi-Color',
    ]
  }, [dropdownConfigs])

  const allowedBrands: string[] = useMemo(() => {
    return dropdownConfigs.filter((c: any) => c.field_name === 'brand').map((c: any) => c.value)
  }, [dropdownConfigs])

  const dropdownsLoaded = dropdownConfigs.length > 0

  const { data: deviceTypesData } = useQuery({
    queryKey: ['device-types'],
    queryFn: () => api.get('/devices/types/', { params: { paginate: 'false' } }).then(r => r.data).catch(() => []),
  })
  const deviceTypes = Array.isArray(deviceTypesData) ? deviceTypesData : (deviceTypesData?.results ?? [])

  const { data: devicesData } = useQuery({
    queryKey: ['devices'],
    queryFn: () => api.get('/devices/devices/?paginate=false').then(r => r.data),
  })
  const devices = devicesData?.results ?? devicesData ?? []

  const { data: activeCompatibilities, refetch: refetchCompatibilities, isFetching: compatibilityLoading, isError: compatibilityError } = useQuery({
    queryKey: ['compatibility', selectedManageProduct?.id],
    queryFn: () => api.get(`/catalog/products/${selectedManageProduct.id}/compatibility/`).then(r => r.data),
    enabled: !!selectedManageProduct && showManageDialog,
  })

  // ── Product page: /catalog/products/:productId (TASK-085) ──────────────────
  const { productId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  // `from`: the catalog list the first product was opened from; `prevName`: set when this page was
  // opened from another product's related products, so Back returns to that product.
  const pageState = location.state as { from?: string; prevName?: string } | null
  const backTo: string = pageState?.from || '/catalog'
  // Opened inside the app: Back is the browser's back (the previous product, or the list at its page
  // and scroll). Opened from a link or a new tab: the catalog list.
  // The device the buyer is shopping for: the one device the list was filtered to. Adds go out for
  // that device only (BR-EXP-002); with none, Add asks which devices.
  const shopDevice = (() => {
    const query = new URLSearchParams((pageState?.from || '').split('?')[1] || '')
    const ids = (query.get('compat_device_id') || query.get('all_device_id') || '').split(',').filter(Boolean)
    return ids.length === 1 ? ids[0] : null
  })()
  const buyerAdd = useBuyerAddProduct(isBuyer, shopDevice)
  const shopDeviceName: string | null = (() => {
    type NamedDevice = { id: string; name?: string; display_name?: string; manufacturer_name?: string }
    const list: NamedDevice[] = Array.isArray(devices) ? devices : []
    const device = shopDevice ? list.find(item => String(item.id) === shopDevice) : null
    return device ? device.display_name || [device.manufacturer_name, device.name].filter(Boolean).join(' ') : null
  })()
  const goBack = () => (pageState?.from ? navigate(-1) : navigate(`/catalog${lastCatalogList()}`))
  // The list being viewed is remembered, so the catalog reopens on it after a product page.
  useEffect(() => { if (!productId) rememberCatalogList(location.search) }, [productId, location.search])
  const pageProduct = useQuery({
    queryKey: ['product', productId],
    queryFn: () => api.get(`/catalog/products/${productId}/`).then(r => r.data),
    enabled: !!productId,
    retry: false,
  })
  const pageCompat = useQuery({
    queryKey: ['compatibility', productId],
    queryFn: () => api.get(`/catalog/products/${productId}/compatibility/`).then(r => r.data),
    enabled: !!productId,
  })
  // The edit form gets the compatibility of the product it edits (page product or quick-view product).
  const editCompatibilities = productId && editingProduct?.id === productId ? pageCompat.data : activeCompatibilities

  const { data: regionalContext } = useQuery({ queryKey: ['buyer-regional-context', user?.id], enabled: isBuyer,
    queryFn: async () => (await api.get('/tenant/operating-regions/context/')).data })

  // Buyer projection query
  const { data: projectionResponse, isLoading: isProjectionLoading, refetch: refreshProjection } = useQuery<{ projection: any | null; reason: string | null }>({
    queryKey: ['my-projection'],
    queryFn: async () => {
      try {
        const res = await api.get('/catalog/my-projection/my_projection/')
        return { projection: res.data, reason: null }
      } catch (err: any) {
        if (err?.response?.status === 404) {
          return { projection: null, reason: err.response?.data?.reason ?? 'no_portfolio_devices' }
        }
        throw err
      }
    },
    enabled: tab === 'projection' && isBuyer,
    retry: false,
  })
  const projection = projectionResponse?.projection ?? null

  // A card or row opens the product page; the list position is remembered for "Back to catalog".
  const handleManageProduct = (p: { id: string }) => {
    try {
      sessionStorage.setItem(SCROLL_KEY, JSON.stringify({ at: location.pathname + location.search, y: window.scrollY }))
    } catch { /* storage unavailable: the list opens at the top */ }
    navigate(`/catalog/products/${p.id}`, { state: { from: location.pathname + location.search } })
  }
  const openRelated = (p: { id: string }) =>
    navigate(`/catalog/products/${p.id}`, { state: { from: backTo, prevName: pageProduct.data?.name || 'previous product' } })

  // Quick view: the same details in a modal, without leaving the list.
  const handleQuickView = async (p: any) => {
    setSelectedManageProduct(p)
    setShowManageDialog(true)
    try {
      const detailRes = await api.get(`/catalog/products/${p.id}/`)
      setSelectedManageProduct(detailRes.data)
    } catch { /* ignored on purpose */ }
  }

  // Old links with ?product=<id> open the product page.
  const productParam = searchParams.get('product')
  useEffect(() => {
    if (productParam) navigate(`/catalog/products/${productParam}`, { replace: true })
  }, [productParam, navigate])

  useEffect(() => {
    if (productId) { window.scrollTo(0, 0); return }
    const saved = readSavedScroll()
    if (!saved || saved.at !== location.pathname + location.search || !saved.y) return
    const y = saved.y
    let tries = 0
    let frame = 0
    // Wait until the list is tall enough again (cached rows render first), then scroll.
    const restore = () => {
      if (document.documentElement.scrollHeight - window.innerHeight >= y || tries++ > 60) { window.scrollTo(0, y); return }
      frame = requestAnimationFrame(restore)
    }
    restore()
    return () => cancelAnimationFrame(frame)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [productId])

  const handleEditProduct = (p: any) => {
    setEditingProduct(p)
    setShowManageDialog(false)
    setShowEditDialog(true)
  }

  const openBulkModal = () => {
    setBulkImagesOnly(false)
    setShowBulkDialog(true)
  }

  const openBulkImagesModal = () => {
    setBulkImagesOnly(true)
    setShowBulkDialog(true)
  }

  const headerActions = (
    <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', maxWidth: { xs: 'calc(100vw - 48px)', md: 'none' }, '& .MuiButton-root': { height: 34, px: 1.75, borderRadius: '999px', fontSize: 12, textTransform: 'none' } }}>
      {(isCixciAdmin || isVendor) && (
        <>
          <Button
            variant="contained"
            size="small"
            startIcon={<AddIcon />}
            onClick={() => setShowAddDialog(true)}
          >
            Add Product
          </Button>
          <Button
            variant="outlined"
            size="small"
            startIcon={<UploadFileIcon />}
            onClick={openBulkModal}
          >
            Bulk Upload
          </Button>
          <Button
            variant="outlined"
            size="small"
            startIcon={<ImageIcon />}
            onClick={openBulkImagesModal}
          >
            Upload Images
          </Button>
        </>
      )}
      {isCixciAdmin && (
        <>
          <Button
            variant="outlined"
            size="small"
            startIcon={<RuleIcon />}
            onClick={() => setShowBatchRevalidate(true)}
          >
            Batch Revalidate
          </Button>
          <Button
            variant="outlined"
            size="small"
            startIcon={<SettingsIcon />}
            onClick={() => setShowDropdownDialog(true)}
          >
            Manage Dropdowns
          </Button>
        </>
      )}
    </Box>
  )

  return (
    <Box>
      {productId ? (
        <Box data-product-page>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1.5, mb: 2, flexWrap: 'wrap' }}>
            <Button startIcon={<ArrowBackIcon />} onClick={goBack}
              sx={{ borderRadius: '999px', textTransform: 'none', fontWeight: 600, px: 1.5, maxWidth: '100%', minWidth: 0 }}>
              <Box component="span" sx={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {pageState?.prevName ? `Back to ${pageState.prevName}` : 'Back to catalog'}
              </Box>
            </Button>
            {isBuyer && pageProduct.data && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, flexWrap: 'wrap' }}>
                {shopDeviceName && (
                  <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>For {shopDeviceName}</Typography>
                )}
                <BuyerAddButton product={pageProduct.data} adder={buyerAdd} />
              </Box>
            )}
          </Box>
          {pageProduct.isLoading ? (
            <Box sx={{ display: 'flex', flexDirection: { xs: 'column', md: 'row' }, gap: 2 }}>
              <Skeleton variant="rounded" height={420} sx={{ flex: '1 1 0', borderRadius: '24px' }} />
              <Skeleton variant="rounded" height={420} sx={{ flex: '2 2 0', borderRadius: '24px' }} />
            </Box>
          ) : pageProduct.isError || !pageProduct.data ? (
            <Alert severity="info">This product is not available. It may have been removed or is not part of your catalog.</Alert>
          ) : (
            <ManageProductDialog
              variant="page"
              open
              onClose={() => navigate(backTo)}
              product={pageProduct.data}
              user={user}
              onProductUpdated={refreshCatalog}
              onEditProduct={handleEditProduct}
              devices={devices}
              activeCompatibilities={pageCompat.data || []}
              refetchCompatibilities={pageCompat.refetch}
              compatibilityLoading={pageCompat.isFetching}
              compatibilityError={pageCompat.isError}
            />
          )}
          {pageProduct.data && (
            <RelatedProducts productId={productId} user={user} onOpen={openRelated} onQuickView={handleQuickView}
              adder={isBuyer ? buyerAdd : undefined} />
          )}
        </Box>
      ) : (
        <>
        {/* Hero: active section title + page actions (page title itself lives in the AppBar) */}
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 2, flexWrap: 'wrap', mb: 2.5 }}>
          <Box sx={{ minWidth: 0 }}>
            <Typography component="h2" sx={{ fontSize: { xs: 18, md: 21 }, fontWeight: 650, letterSpacing: '-0.015em', lineHeight: 1.2, color: 'text.primary' }}>
              {activeTabMeta.label}
            </Typography>
            <Typography sx={{ fontSize: 13, color: 'text.secondary', mt: 0.5, maxWidth: 520 }}>
              {activeTabMeta.description}
            </Typography>
          </Box>
          {headerActions}
        </Box>

        {isCixciAdmin && importAlerts.length > 0 && (
          <Alert
            severity="warning"
            sx={{ mb: 2 }}
            action={
              <IconButton size="small" onClick={() => setAlertsExpanded(v => !v)}>
                {alertsExpanded ? <ExpandLessIcon /> : <ExpandMoreIcon />}
              </IconButton>
            }
          >
            <AlertTitle>Import Data Quality Alerts ({importAlerts.length})</AlertTitle>
            <Collapse in={alertsExpanded}>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5, mt: 1 }}>
                {importAlerts.map((alert: any) => (
                  <Box key={alert.id} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1 }}>
                    <Chip
                      size="small"
                      label={
                        alert.event_type === 'catalog.missing_device_reference' ? 'Missing Devices' :
                        alert.event_type === 'catalog.unresolved_category' ? 'Unmapped Categories' :
                        'Unmapped Colors'
                      }
                      color={alert.event_type === 'catalog.missing_device_reference' ? 'error' : 'warning'}
                      sx={{ minWidth: 130, cursor: alert.event_type === 'catalog.missing_device_reference' ? 'pointer' : undefined }}
                      onClick={alert.event_type === 'catalog.missing_device_reference' ? () => setTab('missing-devices') : undefined}
                    />
                    <Box sx={{ flex: 1 }}>
                      <Typography variant="body2">{alert.message}</Typography>
                      <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 0.5 }}>
                        {(alert.items || []).slice(0, 10).map((item: string) => (
                          <Chip key={item} label={item} size="small" variant="outlined" />
                        ))}
                        {(alert.items || []).length > 10 && (
                          <Chip label={`+${alert.items.length - 10} more`} size="small" variant="outlined" />
                        )}
                      </Box>
                    </Box>
                    <IconButton size="small" onClick={() => dismissAlert.mutate(alert.id)} title="Dismiss">
                      <CloseIcon fontSize="small" />
                    </IconButton>
                  </Box>
                ))}
              </Box>
            </Collapse>
          </Alert>
        )}

        {isBuyer && regionalContext?.enforced && regionalContext.status === 'configuration_required' && <Alert severity="warning" sx={{ mb: 2 }}>
          Configuration Required: contact your administrator to review your Entity Operating Region, Vendor eligibility and regional fee setup.
        </Alert>}

        <WorkTabStyles />
        <Tabs
          value={tab}
          variant="scrollable"
          scrollButtons="auto"
          allowScrollButtonsMobile
          onChange={(_, v) => {
            setTab(v)
            // The tab is kept in the URL so "Back to catalog" from a product page returns to it.
            // Always written, also for All Products, so the catalog URL is never bare inside the catalog
            // (a bare /catalog reopens the last list; CatalogRoute).
            setSearchParams(() => { const next = new URLSearchParams(window.location.search); next.set('tab', v); return next }, { replace: true })
          }}
          sx={{
            mb: 2.5,
            '& .MuiTabs-indicator': { display: 'none' },
            '& .MuiTabs-flexContainer, & .MuiTabs-list': { gap: 1 },
            '& .MuiTab-root': {
              minHeight: 34,
              px: 2,
              fontSize: 12.5,
              py: 0,
              borderRadius: '999px',
              border: 1,
              borderColor: 'divider',
              bgcolor: 'background.paper',
              color: 'text.primary',
              fontWeight: 600,
              transition: 'background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease',
              '&:hover': { borderColor: 'text.secondary' },
            },
            '& .MuiTab-root.Mui-selected': {
              bgcolor: 'text.primary',
              borderColor: 'text.primary',
              color: 'background.paper',
            },
          }}
        >
          <Tab label={TAB_META.products.label} value="products" />
          {isCixciAdmin && <Tab label={TAB_META['api-imports'].label} value="api-imports" />}
          {user?.is_cixci_admin && <Tab value="vendor-audit" sx={workCounts.data?.vendor_audit.total ? workTabSx : undefined} label={<Box component="span" sx={{ display: 'inline-flex', alignItems: 'center' }}>
            {TAB_META['vendor-audit'].label}
            <WorkBadge count={workCounts.data?.vendor_audit.total || 0} title={`To do in Vendor Audit: ${[
              [workCounts.data?.vendor_audit.not_imported, 'not imported'], [workCounts.data?.vendor_audit.review, 'to review'],
              [workCounts.data?.vendor_audit.draft, 'drafts to activate']].filter(([value]) => value).map(([value, text]) => `${value} ${text}`).join(', ')}`} />
          </Box>} />}
          {isCixciAdmin && <Tab value="missing-devices" sx={workCounts.data?.missing_devices.total ? workTabSx : undefined} label={<Box component="span" sx={{ display: 'inline-flex', alignItems: 'center' }}>
            {TAB_META['missing-devices'].label}
            <WorkBadge count={workCounts.data?.missing_devices.total || 0} title={`${workCounts.data?.missing_devices.missing || 0} vendor device names to add or link`} />
          </Box>} />}
          {isBuyer && <Tab label={TAB_META.projection.label} value="projection" />}
          {isBuyer && <Tab label={TAB_META.export_jobs.label} value="export_jobs" />}
        </Tabs>

        {tab === 'api-imports' && isCixciAdmin && <VendorImportReviewTab initialConnection={searchParams.get('connection') || ''} onEditProduct={handleEditProduct}/>}

        {tab === 'missing-devices' && isCixciAdmin && <MissingDevicesTab />}
        {tab === 'vendor-audit' && user?.is_cixci_admin && <VendorAuditTab user={user} dropdownConfigs={dropdownConfigs} />}

        {tab === 'products' && (
          <AllProductsTab
            user={user}
            onManageProduct={handleManageProduct}
          onQuickView={handleQuickView}
            onEditProduct={handleEditProduct}
            dropdownConfigs={dropdownConfigs}
            allowedCategories={allowedCategories}
            allowedBrands={allowedBrands}
            allowedColors={allowedColors}
          />
        )}

        {tab === 'projection' && isBuyer && (
          <CompatibilityTab
            user={user}
            onManageProduct={handleManageProduct}
          onQuickView={handleQuickView}
            projection={projection}
            refreshProjection={() => refreshProjection()}
            isProjectionLoading={isProjectionLoading}
            allowedCategories={allowedCategories}
            allowedBrands={allowedBrands}
            allowedColors={allowedColors}
          />
        )}

        {tab === 'export_jobs' && isBuyer && (
          <ExportJobsTab user={user} />
        )}

        </>
      )}

      {/* All dialogs rendered at page level */}
      <ProductFormDialog
        open={showAddDialog}
        onClose={() => setShowAddDialog(false)}
        onSaved={() => { setShowAddDialog(false); refreshCatalog() }}
        mode="add"
        user={user}
        allowedBrands={allowedBrands}
        allowedCategories={allowedCategories}
        allowedColors={allowedColors}
        devices={devices}
        deviceTypes={deviceTypes}
        dropdownConfigs={dropdownConfigs}
      />

      <ProductFormDialog
        open={showEditDialog}
        onClose={() => { setShowEditDialog(false); setEditingProduct(null) }}
        onSaved={() => { setShowEditDialog(false); setEditingProduct(null); refreshCatalog() }}
        mode="edit"
        product={editingProduct}
        user={user}
        allowedBrands={allowedBrands}
        allowedCategories={allowedCategories}
        allowedColors={allowedColors}
        devices={devices}
        deviceTypes={deviceTypes}
        activeCompatibilities={editCompatibilities}
        dropdownConfigs={dropdownConfigs}
      />

      <ManageProductDialog
        open={showManageDialog}
        onClose={() => { setShowManageDialog(false); setSelectedManageProduct(null) }}
        product={selectedManageProduct}
        user={user}
        onProductUpdated={refreshCatalog}
        onEditProduct={handleEditProduct}
        devices={devices}
        activeCompatibilities={activeCompatibilities || []}
        refetchCompatibilities={refetchCompatibilities}
        compatibilityLoading={compatibilityLoading}
        compatibilityError={compatibilityError}
      />

      <BulkUploadDialog
        open={showBulkDialog}
        onClose={() => { setShowBulkDialog(false); setBulkImagesOnly(false) }}
        onUploaded={refreshCatalog}
        user={user}
        allowedCategories={allowedCategories}
        allowedColors={allowedColors}
        allowedBrands={allowedBrands}
        dropdownsLoaded={dropdownsLoaded}
        imagesOnly={bulkImagesOnly}
      />

      <DropdownManagerDialog
        open={showDropdownDialog}
        onClose={() => setShowDropdownDialog(false)}
        dropdownConfigs={dropdownConfigs}
        onConfigChanged={() => refetchDropdownConfigs()}
      />

      <BatchRevalidateDialog
        open={showBatchRevalidate}
        onClose={() => setShowBatchRevalidate(false)}
        categories={allowedCategories}
      />

      {/* The buyer's selection stays at the bottom of the screen while scrolling (client, 2026-12-22). */}
      {isBuyer && <BuyerSelectionDrawer />}
      <ConfirmDialog {...dialogProps} />
    </Box>
  )
}
