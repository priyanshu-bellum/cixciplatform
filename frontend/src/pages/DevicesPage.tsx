import { useState, useMemo, useEffect, useRef } from 'react'
import CompatibilityFields from '../components/CompatibilityFields'
import CompatibilityValuesManager from '../components/CompatibilityValuesManager'
import { normalizedRules, COMPATIBILITY_LABELS } from '../hooks/useCompatibilityOptions'
import { useQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import IconButton from '@mui/material/IconButton'
import TextField from '@mui/material/TextField'
import Select from '@mui/material/Select'
import MenuItem from '@mui/material/MenuItem'
import FormControl from '@mui/material/FormControl'
import InputLabel from '@mui/material/InputLabel'
import Table from '@mui/material/Table'
import TableHead from '@mui/material/TableHead'
import TableBody from '@mui/material/TableBody'
import TableRow from '@mui/material/TableRow'
import TableCell from '@mui/material/TableCell'
import TableContainer from '@mui/material/TableContainer'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Chip from '@mui/material/Chip'
import Tabs from '@mui/material/Tabs'
import Tab from '@mui/material/Tab'
import Tooltip from '@mui/material/Tooltip'
import Card from '@mui/material/Card'
import CardContent from '@mui/material/CardContent'
import Alert from '@mui/material/Alert'
import Checkbox from '@mui/material/Checkbox'
import FormControlLabel from '@mui/material/FormControlLabel'
import CircularProgress from '@mui/material/CircularProgress'
import Skeleton from '@mui/material/Skeleton'
import Divider from '@mui/material/Divider'
import Paper from '@mui/material/Paper'
import AddIcon from '@mui/icons-material/Add'
import SmartphoneIcon from '@mui/icons-material/Smartphone'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import CheckIcon from '@mui/icons-material/Check'
import DeleteIcon from '@mui/icons-material/Delete'
import CloseIcon from '@mui/icons-material/Close'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutlined'
import DownloadIcon from '@mui/icons-material/Download'
import SettingsIcon from '@mui/icons-material/Settings'
import GridViewIcon from '@mui/icons-material/GridView'
import ViewListIcon from '@mui/icons-material/ViewList'
import api from '../lib/apiClient'
import { useAuthStore } from '../stores/authStore'
import Pagination, { usePagination } from '../components/Pagination'
import StatusChip from '../components/data-display/StatusChip'
import SearchBar from '../components/forms/SearchBar'
import ConfirmDialog from '../components/feedback/ConfirmDialog'
import { useConfirmDialog } from '../hooks/useConfirmDialog'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import { useSnackbar } from '../components/feedback/SnackbarProvider'
import { formatCurrency, formatDate } from '../lib/formatters'
import { MONO_FONT } from '../theme/typography'
import { DeviceCard, PortfolioDeviceCard, DeviceCardSkeleton, DeviceStat } from './devices/DeviceCards'
import DeviceMarketFields from './devices/DeviceMarketFields'
import { type MarketValue, newMarket, marketFrom, marketPayload, marketError } from './devices/deviceMarket'

function parseApiError(err: any, fallback: string = 'An error occurred'): string {
  const data = err?.response?.data
  if (!data) return fallback
  if (typeof data === 'string') return data

  const target = data.detail !== undefined ? data.detail : data

  if (typeof target === 'string') return target
  if (Array.isArray(target)) return target.join(' ')

  if (typeof target === 'object' && target !== null) {
    const messages: string[] = []
    Object.entries(target).forEach(([field, val]) => {
      if (field === 'status_code') return
      const fieldLabel = field.charAt(0).toUpperCase() + field.slice(1).replace(/_/g, ' ')
      const valStr = Array.isArray(val)
        ? val.join(' ')
        : (typeof val === 'object' && val !== null ? JSON.stringify(val) : String(val))
      messages.push(`${fieldLabel}: ${valStr}`)
    })
    if (messages.length > 0) return messages.join('; ')
  }

  return fallback
}

export function parseWirelessCharging(val: string | null | undefined): string[] {
  if (!val) return []
  const parts = val.split(/[+,;/]+/).map(s => s.trim()).filter(Boolean)
  const result: string[] = []
  for (const p of parts) {
    const pl = p.toLowerCase()
    if (pl === 'magsafe') {
      if (!result.includes('MagSafe')) result.push('MagSafe')
    } else if (pl === 'qi2') {
      if (!result.includes('Qi2')) result.push('Qi2')
    } else if (pl === 'qi') {
      if (!result.includes('Qi')) result.push('Qi')
    } else if (pl === 'not compatible' || pl === 'not_compatible' || pl === 'none' || pl === 'n/a') {
      if (!result.includes('Not Compatible')) result.push('Not Compatible')
    } else if (p && !result.includes(p)) {
      result.push(p)
    }
  }
  return result
}

// Shared pill styling for the page toolbar, tabs and actions
const pillButtonSx = { height: 34, px: 1.75, borderRadius: '999px', fontSize: 12, textTransform: 'none', whiteSpace: 'nowrap' }
const fieldSx = { '& .MuiOutlinedInput-root': { borderRadius: '14px' } }
const searchSx = { flex: '1 1 280px', maxWidth: 520, '& .MuiOutlinedInput-root': { borderRadius: '999px', bgcolor: 'var(--bg-elevated)' } }
const toolbarSx = { p: { xs: 1.5, md: 2 }, mb: 2.5, borderRadius: '20px', display: 'flex', flexDirection: 'column', gap: 1.75 }
const emptyStateSx = { display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8, px: 2, gap: 1, border: '1px dashed', borderColor: 'divider', borderRadius: '20px' }
const viewToggleSx = { display: 'flex', alignItems: 'center', gap: '2px', height: 34, p: '3px', border: 1, borderColor: 'divider', borderRadius: '999px' }
const viewButtonSx = (active: boolean) => ({
  height: 26,
  px: 1.5,
  minWidth: 0,
  borderRadius: '999px',
  fontSize: 12,
  fontWeight: 600,
  textTransform: 'none',
  bgcolor: active ? 'text.primary' : 'transparent',
  color: active ? 'background.paper' : 'text.secondary',
  '&:hover': { bgcolor: active ? 'text.primary' : 'action.hover' },
})
const filterChipSx = (active: boolean) => ({
  appearance: 'none',
  font: 'inherit',
  fontSize: 12,
  fontWeight: 600,
  height: 30,
  px: 1.5,
  borderRadius: '999px',
  border: 1,
  borderColor: active ? 'text.primary' : 'divider',
  bgcolor: active ? 'text.primary' : 'background.paper',
  color: active ? 'background.paper' : 'text.primary',
  cursor: 'pointer',
  whiteSpace: 'nowrap',
  transition: 'background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease',
  '&:hover': { borderColor: active ? 'text.primary' : 'text.secondary' },
  '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 2 },
})
const pillTabsSx = {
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
  '& .MuiTab-root.Mui-selected': { bgcolor: 'text.primary', borderColor: 'text.primary', color: 'background.paper' },
}

// Device lifecycle status shown to users: future-dated inactive devices read as "launching"
const getDisplayStatus = (status: string, launchDate?: string) => status === 'launching' || (status === 'inactive' && launchDate && new Date(launchDate) > new Date()) ? 'launching' : status

export default function DevicesPage() {
  const navigate = useNavigate()
  const { user } = useAuthStore()
  const { showSnackbar } = useSnackbar()
  const { dialogProps, confirm } = useConfirmDialog()
  const isBuyer = user?.company_type === 'buyer'
  const isCixciAdmin = user?.is_cixci_admin || user?.company_type === 'cixci_internal'
  const canImportDevices = isCixciAdmin || (!isBuyer && user?.capabilities && Array.isArray(user.capabilities) && user.capabilities.some((c: any) => c.code === 'devices.device.import'))
  const canManageDropdowns = isCixciAdmin || (!isBuyer && user?.capabilities && Array.isArray(user.capabilities) && user.capabilities.some((c: any) => c.code === 'devices.type.manage' || c.code === 'devices.manufacturer.manage'))

  const [search, setSearch] = useState('')
  const [filterManufacturer, setFilterManufacturer] = useState('')
  const [filterType, setFilterType] = useState('')
  const [filterStatus, setFilterStatus] = useState('')
  // null: not chosen yet; a buyer with devices in My Portfolio starts there (client, 2026-12-22).
  const [tabChoice, setTab] = useState<'devices' | 'portfolio' | null>(null)
  const [viewMode, setViewMode] = useState<'cards' | 'table'>('cards')

  // Modals state
  const [showAddModal, setShowAddModal] = useState(false)
  const [showImportModal, setShowImportModal] = useState(false)

  // Add form fields state
  const [addManufacturer, setAddManufacturer] = useState('')
  const [addName, setAddName] = useState('')
  const [addDeviceType, setAddDeviceType] = useState('')
  const [addLaunchDate, setAddLaunchDate] = useState('')
  const [addCharging, setAddCharging] = useState('')
  const [addStorage, setAddStorage] = useState('')
  const [addMaxStorage, setAddMaxStorage] = useState('')
  const [addHeadphone, setAddHeadphone] = useState('')
  const [addBluetooth, setAddBluetooth] = useState('')
  const [addWireless, setAddWireless] = useState<string[]>([])
  const [addWatchCase, setAddWatchCase] = useState('')
  const [addMarket, setAddMarket] = useState<MarketValue>(newMarket)
  const [addError, setAddError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)

  // Modals state
  const [showDropdownModal, setShowDropdownModal] = useState(false)
  const [dropdownSection, setDropdownSection] = useState('taxonomy')
  const [manageField, setManageField] = useState<'manufacturer' | 'device_type'>('manufacturer')
  const [addingDropdownValue, setAddingDropdownValue] = useState(false)
  const [newDropdownValue, setNewDropdownValue] = useState('')
  const [dropdownError, setDropdownError] = useState<string | null>(null)
  const dropdownListRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (showDropdownModal) {
      setDropdownSection('taxonomy')
      setManageField('manufacturer')
      setDropdownError(null)
    }
  }, [showDropdownModal])

  // Device Type Configuration States
  const [editingTypeConfig, setEditingTypeConfig] = useState<any | null>(null)
  const [typeConfigStatus, setTypeConfigStatus] = useState('active')
  const [typeConfigAutoMappingEligible, setTypeConfigAutoMappingEligible] = useState(true)
  const [typeConfigSupportedCategories, setTypeConfigSupportedCategories] = useState<string[]>([])
  const [typeConfigRules, setTypeConfigRules] = useState<Record<string, { mode: string; default?: string; default_value?: string; condition_field?: string; condition_values?: string[] }>>({})

  const { data: dropdownConfigsData } = useQuery({
    queryKey: ['dropdown-configs'],
    queryFn: () => api.get('/catalog/dropdown-configs/?paginate=false').then(r => r.data),
  })
  const categories = useMemo(() => {
    const data = dropdownConfigsData?.results ?? dropdownConfigsData ?? []
    return data.filter((c: any) => c.field_name === 'product_category').map((c: any) => c.value)
  }, [dropdownConfigsData])

  useEffect(() => {
    if (editingTypeConfig) {
      setTypeConfigStatus(editingTypeConfig.status || 'active')
      setTypeConfigAutoMappingEligible(editingTypeConfig.auto_mapping_eligible !== false)
      const existingCats = editingTypeConfig.supported_accessory_categories || []
      setTypeConfigSupportedCategories(existingCats.length > 0 ? existingCats : (categories || []))
      const rules = normalizedRules(editingTypeConfig.compatibility_rules)
      setTypeConfigRules({ ...rules, maximum_supported_storage: rules.memory_capacity })
    }
  }, [editingTypeConfig, categories])

  // Edit / Detail Modal state
  const [editingDevice, setEditingDevice] = useState<any>(null)
  const [editTab, setEditTab] = useState<'details' | 'compatibility' | 'products' | 'audit'>('details')

  // Compatible Products tab state
  const [compProdSearch, setCompProdSearch] = useState('')
  const [compProdVendor, setCompProdVendor] = useState('')
  const [compProdCategory, setCompProdCategory] = useState('')
  const [compProdStatus, setCompProdStatus] = useState('')

  // Product detail preview dialog (opened from Compatible Products tab)
  const [previewProduct, setPreviewProduct] = useState<any>(null)
  const [previewProductDetail, setPreviewProductDetail] = useState<any>(null)
  const [isLoadingPreview, setIsLoadingPreview] = useState(false)

  const handleViewProduct = async (product: any) => {
    setPreviewProduct(product)
    setPreviewProductDetail(null)
    setIsLoadingPreview(true)
    try {
      const resp = await api.get(`/catalog/products/${product.id}/`)
      setPreviewProductDetail(resp.data)
    } catch {
      setPreviewProductDetail(product)
    } finally {
      setIsLoadingPreview(false)
    }
  }

  // Remove confirmation state
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null)
  const [confirmRemoveName, setConfirmRemoveName] = useState('')
  const [editManufacturer, setEditManufacturer] = useState('')
  const [editName, setEditName] = useState('')
  const [editDeviceType, setEditDeviceType] = useState('')
  const [editLaunchDate, setEditLaunchDate] = useState('')
  const [editStatus, setEditStatus] = useState('')
  const [editCharging, setEditCharging] = useState('')
  const [editStorage, setEditStorage] = useState('')
  const [editMaxStorage, setEditMaxStorage] = useState('')
  const [editHeadphone, setEditHeadphone] = useState('')
  const [editBluetooth, setEditBluetooth] = useState('')
  const [editWireless, setEditWireless] = useState<string[]>([])
  const [editWatchCase, setEditWatchCase] = useState('')
  const [editMarket, setEditMarket] = useState<MarketValue>(newMarket)
  const [editError, setEditError] = useState('')
  const [isSubmittingEdit, setIsSubmittingEdit] = useState(false)

  // Device Audit History Query
  const [selectedDeviceIdForAudit, setSelectedDeviceIdForAudit] = useState<string | null>(null)
  const { data: auditHistory } = useQuery({
    queryKey: ['device-audit', selectedDeviceIdForAudit],
    queryFn: () => api.get(`/devices/devices/${selectedDeviceIdForAudit}/audit_history/`).then(r => r.data),
    enabled: !!selectedDeviceIdForAudit,
  })

  // Compatible Products Query
  const { data: compProductsData, isLoading: isLoadingCompProducts } = useQuery({
    queryKey: ['device-compatible-products', selectedDeviceIdForAudit],
    queryFn: () => api.get('/catalog/products/', { params: { device_id: selectedDeviceIdForAudit, paginate: 'false' } }).then(r => r.data),
    enabled: !!selectedDeviceIdForAudit && editTab === 'products',
  })

  const compProducts = useMemo(() => {
    const list = compProductsData?.results ?? compProductsData ?? []
    return Array.isArray(list) ? list : []
  }, [compProductsData])

  const vendors = useMemo(() => {
    const set = new Set<string>()
    const list: { id: string, name: string }[] = []
    compProducts.forEach((p: any) => {
      if (p.vendor_name && !set.has(p.vendor_name)) {
        set.add(p.vendor_name)
        list.push({ id: p.vendor_company_reference || '', name: p.vendor_name })
      }
    })
    return list.sort((a, b) => a.name.localeCompare(b.name))
  }, [compProducts])

  const stats = useMemo(() => {
    let total = 0
    let active = 0
    let inactive = 0
    let eol = 0
    let outOfStock = 0
    let other = 0

    compProducts.forEach((p: any) => {
      total++
      const st = String(p.status).toLowerCase()
      if (st === 'active') active++
      else if (st === 'inactive') inactive++
      else if (st === 'eol') eol++
      else if (st === 'out_of_stock') outOfStock++
      else other++
    })

    return { total, active, inactive, eol, outOfStock, other }
  }, [compProducts])

  const filteredCompProducts = useMemo(() => {
    let list = compProducts

    if (compProdSearch.trim()) {
      const q = compProdSearch.toLowerCase().trim()
      list = list.filter((p: any) =>
        (p.name && p.name.toLowerCase().includes(q)) ||
        (p.sku && p.sku.toLowerCase().includes(q)) ||
        (p.upc && p.upc.toLowerCase().includes(q))
      )
    }

    if (compProdVendor) {
      list = list.filter((p: any) => p.vendor_company_reference === compProdVendor)
    }

    if (compProdCategory) {
      list = list.filter((p: any) => p.product_category === compProdCategory)
    }

    if (compProdStatus) {
      list = list.filter((p: any) => p.status === compProdStatus)
    }

    return list
  }, [compProducts, compProdSearch, compProdVendor, compProdCategory, compProdStatus])

  // Import state
  const importFileRef = useRef<HTMLInputElement>(null)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [importMode, setImportMode] = useState('Create New Only')
  const [importErrors, setImportErrors] = useState<any[]>([])
  const [importErrorGeneral, setImportErrorGeneral] = useState('')
  const [isImporting, setIsImporting] = useState(false)
  const [importSuccess, setImportSuccess] = useState('')

  const resetImportState = () => {
    setImportFile(null)
    if (importFileRef.current) importFileRef.current.value = ''
    setImportErrors([])
    setImportErrorGeneral('')
    setImportSuccess('')
    setImportMode('Create New Only')
  }

  const resetAddState = () => {
    setAddMarket(newMarket())
    setAddManufacturer('')
    setAddName('')
    setAddDeviceType('')
    setAddLaunchDate('')
    setAddCharging('')
    setAddStorage('')
    setAddMaxStorage('')
    setAddHeadphone('')
    setAddBluetooth('')
    setAddWireless([])
    setAddWatchCase('')
    setAddError('')
  }

  const [portfolioSearch, setPortfolioSearch] = useState('')
  const [portfolioMfg, setPortfolioMfg] = useState('')
  const [portfolioType, setPortfolioType] = useState('')

  // TanStack queries
  // Debounced search + previous results kept on screen so the list does not flash while typing
  const debouncedSearch = useDebouncedValue(search, 300)
  const { data, isLoading: isFirstLoad, isPlaceholderData, refetch: refreshDevices } = useQuery({
    queryKey: ['devices', debouncedSearch, filterManufacturer, filterType, filterStatus],
    queryFn: () => api.get('/devices/devices/', {
      params: {
        search: debouncedSearch,
        manufacturer: filterManufacturer || undefined,
        device_type: filterType || undefined,
        lifecycle_status: filterStatus || undefined,
        paginate: 'false',
      }
    }).then(r => r.data),
    placeholderData: (previous: any) => previous,
  })
  // Skeletons on the first load and while a new search / filter loads.
  const isLoading = isFirstLoad || isPlaceholderData

  const { data: portfolio, refetch: refreshPortfolio } = useQuery({
    queryKey: ['my-devices'],
    queryFn: () => api.get('/devices/portfolio/my_devices/').then(r => r.data),
    enabled: isBuyer,
  })
  const tab = tabChoice ?? (isBuyer && (portfolio?.length ?? 0) > 0 ? 'portfolio' : 'devices')

  const { data: manufacturersData, refetch: refetchManufacturers } = useQuery({
    queryKey: ['manufacturers'],
    queryFn: () => api.get('/devices/manufacturers/', { params: { paginate: 'false' } }).then(r => r.data),
  })

  const { data: typesData, refetch: refetchTypes } = useQuery({
    queryKey: ['device-types'],
    queryFn: () => api.get('/devices/types/', { params: { paginate: 'false' } }).then(r => r.data),
  })

  const devicesRaw = data?.results ?? (Array.isArray(data) ? data : [])
  const devices = useMemo(() => {
    return [...devicesRaw].sort((a: any, b: any) => {
      const dateA = a.launch_date ? new Date(a.launch_date).getTime() : 0
      const dateB = b.launch_date ? new Date(b.launch_date).getTime() : 0
      return dateB - dateA
    })
  }, [devicesRaw])
  const myDevices = portfolio ?? []

  const filteredMyDevices = useMemo(() => {
    let list = portfolio ?? []
    if (portfolioSearch.trim()) {
      const q = portfolioSearch.toLowerCase().trim()
      list = list.filter((ref: any) =>
        (ref.device_name && ref.device_name.toLowerCase().includes(q)) ||
        (ref.device_sku && ref.device_sku.toLowerCase().includes(q)) ||
        (ref.device_model_number && ref.device_model_number.toLowerCase().includes(q)) ||
        (ref.device_manufacturer && ref.device_manufacturer.toLowerCase().includes(q))
      )
    }
    if (portfolioMfg) {
      list = list.filter((ref: any) => ref.device_manufacturer_id === portfolioMfg)
    }
    if (portfolioType) {
      list = list.filter((ref: any) => ref.device_type_id === portfolioType)
    }
    // Newest launch first, as All Devices: this year's phones, then last year's (client, 2026-12-23); no date last.
    type Row = { device_launch_date?: string | null; device_name?: string }
    const launched = (ref: Row) => (ref.device_launch_date ? new Date(ref.device_launch_date).getTime() : 0)
    return [...list].sort((a: Row, b: Row) => launched(b) - launched(a) || String(a.device_name || '').localeCompare(String(b.device_name || '')))
  }, [portfolio, portfolioSearch, portfolioMfg, portfolioType])

  const {
    currentPage: devicePage,
    setCurrentPage: setDevicePage,
    totalPages: totalDevicePages,
    totalItems: totalDevices,
    paginatedItems: paginatedDevices,
  } = usePagination(devices, 50)

  useEffect(() => {
    setDevicePage(1)
  }, [search, filterManufacturer, filterType, filterStatus, setDevicePage])

  const {
    currentPage: portfolioPage,
    setCurrentPage: setPortfolioPage,
    totalPages: totalPortfolioPages,
    totalItems: totalPortfolioDevices,
    paginatedItems: paginatedMyDevices,
  } = usePagination(filteredMyDevices, 50)

  useEffect(() => {
    setPortfolioPage(1)
  }, [portfolioSearch, portfolioMfg, portfolioType, setPortfolioPage])

  const manufacturers = manufacturersData?.results ?? manufacturersData ?? []
  const deviceTypes = typesData?.results ?? typesData ?? []

  const activeManufacturers = manufacturers.filter((m: any) => m.is_active !== false)
  const activeDeviceTypes = deviceTypes.filter((t: any) => t.is_active !== false && t.status === 'active')
  // The Compatible Products category filter lists the categories of the products that
  // actually match this device. The type's saved "supported categories" list is not used
  // for matching and went stale when categories were added later (Mount Holders, Wireless Chargers).
  const compProductCategories = useMemo(() => Array.from(new Set(compProducts
    .map((p: { product_category?: string }) => p.product_category).filter((c): c is string => !!c)))
    .sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' })), [compProducts])

  // Set of device IDs currently in the portfolio
  const portfolioDeviceIds = new Set(
    myDevices.filter((ref: any) => ref.active_flag).map((ref: any) => ref.device)
  )

  // Counts for the summary tiles, derived from the devices matching the current filters
  const deviceStats = useMemo(() => {
    const counts = { total: devices.length, available: 0, launching: 0, inactive: 0, eol: 0, manufacturers: 0 }
    const makers = new Set<string>()
    devices.forEach((d: any) => {
      const status = getDisplayStatus(d.lifecycle_status, d.launch_date)
      if (status === 'available') counts.available++
      else if (status === 'launching') counts.launching++
      else if (status === 'inactive') counts.inactive++
      else if (status === 'eol') counts.eol++
      const maker = d.manufacturer_name ?? d.manufacturer
      if (maker) makers.add(String(maker))
    })
    counts.manufacturers = makers.size
    return counts
  }, [devices])

  const handleAdd = async (deviceId: string) => {
    try {
      await api.post('/devices/portfolio/add/', { device_id: deviceId })
      refreshPortfolio()
    } catch {
      showSnackbar('Failed to add device to portfolio.', 'error')
    }
  }

  const handleRemoveClick = (deviceId: string, deviceName: string) => {
    setConfirmRemoveId(deviceId)
    setConfirmRemoveName(deviceName)
  }

  const handleConfirmRemove = async () => {
    if (!confirmRemoveId) return
    try {
      await api.post('/devices/portfolio/remove/', { device_id: confirmRemoveId })
      refreshPortfolio()
    } catch {
      showSnackbar('Failed to remove device from portfolio.', 'error')
    } finally {
      setConfirmRemoveId(null)
      setConfirmRemoveName('')
    }
  }

  const handlePortfolioDeviceClick = async (ref: any) => {
    const found = devices.find((d: any) => d.id === ref.device)
    if (found) {
      handleRowClick(found)
    } else {
      try {
        const resp = await api.get(`/devices/devices/${ref.device}/`)
        handleRowClick(resp.data)
      } catch {
        handleRowClick({
          id: ref.device,
          name: ref.device_name,
          manufacturer_name: ref.device_manufacturer,
          lifecycle_status: ref.active_flag ? 'available' : 'inactive',
        })
      }
    }
  }

  const handleAddDropdownValue = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newDropdownValue.trim() || addingDropdownValue) return
    setDropdownError(null)
    setAddingDropdownValue(true)
    try {
      if (manageField === 'manufacturer') {
        await api.post('/devices/manufacturers/', {
          name: newDropdownValue.trim(),
        })
        await refetchManufacturers()
      } else {
        await api.post('/devices/types/', {
          name: newDropdownValue.trim(),
        })
        await refetchTypes()
      }
      setNewDropdownValue('')
      dropdownListRef.current?.scrollTo({ top: 0 })
    } catch (err: any) {
      setDropdownError(parseApiError(err, 'Failed to add value.'))
    } finally {
      setAddingDropdownValue(false)
    }
  }

  const handleDeleteDropdownValue = async (id: string) => {
    setDropdownError(null)
    const confirmed = await confirm({
      title: 'Delete Value',
      message: 'Are you sure you want to delete this value? This action cannot be undone.',
      confirmLabel: 'Delete',
      confirmColor: 'error',
    })
    if (!confirmed) return
    try {
      if (manageField === 'manufacturer') {
        await api.delete(`/devices/manufacturers/${id}/`)
        refetchManufacturers()
      } else {
        await api.delete(`/devices/types/${id}/`)
        refetchTypes()
      }
    } catch (err: any) {
      setDropdownError(parseApiError(err, 'Failed to delete value.'))
    }
  }

  const handleSaveTypeConfig = async (e: React.FormEvent) => {
    e.preventDefault()
    setDropdownError(null)
    try {
      await api.patch(`/devices/types/${editingTypeConfig.id}/`, {
        status: typeConfigStatus,
        auto_mapping_eligible: typeConfigAutoMappingEligible,
        supported_accessory_categories: typeConfigSupportedCategories,
        compatibility_rules: typeConfigRules,
      })
      setEditingTypeConfig(null)
      refetchTypes()
    } catch (err: any) {
      setDropdownError(parseApiError(err, 'Failed to save configuration.'))
    }
  }

  // A buyer opens a device from All Devices only once it is in My Portfolio, and then sees its products;
  // the device details are not for buyers (client, 2026-12-23). Others open the device details.
  const openDevice = (d: { id: string }): (() => void) | undefined => {
    if (!isBuyer) return () => handleRowClick(d)
    return portfolioDeviceIds.has(d.id) ? () => navigate(`/catalog?tab=projection&compat_device_id=${d.id}`) : undefined
  }

  const handleRowClick = (d: any) => {
    setEditingDevice(d)
    setEditMarket(marketFrom(d))
    setEditTab('details')
    setEditManufacturer(d.manufacturer || '')
    setEditName(d.name || '')
    setEditDeviceType(d.device_type || '')

    let formattedLaunchDate = ''
    if (d.launch_date) {
      const parts = d.launch_date.split('/')
      if (parts.length === 3) {
        formattedLaunchDate = `${parts[2]}-${parts[0].padStart(2, '0')}-${parts[1].padStart(2, '0')}`
      } else {
        formattedLaunchDate = d.launch_date
      }
    }
    setEditLaunchDate(formattedLaunchDate)

    setEditStatus(d.lifecycle_status || 'available')
    setEditCharging(d.compatible_charging_interface || 'Not Compatible')
    setEditStorage(d.storage_expansion_compatibility || 'Not Compatible')
    setEditMaxStorage(d.maximum_supported_storage || 'Not Compatible')
    setEditHeadphone(d.headphone_jack_compatibility || 'Not Compatible')
    setEditBluetooth(d.bluetooth_compatibility || 'Yes')
    setEditWireless(parseWirelessCharging(d.wireless_charging_compatibility))
    setEditWatchCase(d.compatible_watch_case_size || 'Not Compatible')
    setEditError('')
    setSelectedDeviceIdForAudit(d.id)
    setCompProdSearch('')
    setCompProdVendor('')
    setCompProdCategory('')
    setCompProdStatus('')
  }

  // Global search opens a device with ?device=<id>; the parameter is dropped once used.
  const [searchParams, setSearchParams] = useSearchParams()
  const deviceParam = searchParams.get('device')
  useEffect(() => {
    if (!deviceParam) return
    let cancelled = false
    api.get(`/devices/devices/${deviceParam}/`).then(res => { if (!cancelled) handleRowClick(res.data) })
      .catch(() => { /* not visible to this user: nothing opens */ })
      .finally(() => {
        if (!cancelled) setSearchParams(prev => { const next = new URLSearchParams(prev); next.delete('device'); return next }, { replace: true })
      })
    return () => { cancelled = true }
  }, [deviceParam, setSearchParams])

  const selectedEditTypeObj = deviceTypes.find((t: any) => t.id === editDeviceType)

  const handleUpdateDevice = async (e: React.FormEvent) => {
    e.preventDefault()
    setEditError('')
    setIsSubmittingEdit(true)

    if (!editManufacturer) {
      setEditError('Manufacturer is required.')
      setIsSubmittingEdit(false)
      return
    }
    if (!editName.trim()) {
      setEditError('Device Name is required.')
      setIsSubmittingEdit(false)
      return
    }
    if (!editDeviceType) {
      setEditError('Device Type is required.')
      setIsSubmittingEdit(false)
      return
    }

    if (marketError(editMarket)) {
      setEditError(marketError(editMarket))
      setIsSubmittingEdit(false)
      return
    }
    const payload: any = {
      manufacturer: editManufacturer,
      name: editName.trim(),
      device_type: editDeviceType,
      launch_date: editLaunchDate ? formatLaunchDate(editLaunchDate) : null,
      lifecycle_status: editStatus,
      ...marketPayload(editMarket),
    }

    // Dynamic validation and payload based on device type compatibility_rules
    const editNormalized = normalizedRules(selectedEditTypeObj?.compatibility_rules)
    const editRules: Record<string, any> = { ...editNormalized, maximum_supported_storage: editNormalized.memory_capacity }
    const editIsReq = (key: string) => editRules[key]?.mode === 'required'
    const editIsVisible = (key: string) => (editRules[key]?.mode || 'hidden') !== 'hidden'

    const EDIT_FIELD_LABELS: Record<string, string> = {
      compatible_charging_interface: 'Charging Interface',
      storage_expansion_compatibility: 'Storage Expansion',
      maximum_supported_storage: 'Maximum Expansion',
      headphone_jack_compatibility: 'Headphone Jack',
      bluetooth_compatibility: 'Bluetooth Compatibility',
      wireless_charging_compatibility: 'Wireless Charging Compatibility',
      compatible_watch_case_size: 'Watch Case Size',
    }
    const EDIT_FIELD_VALUES: Record<string, string | string[]> = {
      compatible_charging_interface: editCharging,
      storage_expansion_compatibility: editStorage,
      maximum_supported_storage: editMaxStorage,
      headphone_jack_compatibility: editHeadphone,
      bluetooth_compatibility: editBluetooth,
      wireless_charging_compatibility: editWireless,
      compatible_watch_case_size: editWatchCase,
    }

    for (const [key, label] of Object.entries(EDIT_FIELD_LABELS)) {
      if (editIsReq(key)) {
        const val = EDIT_FIELD_VALUES[key]
        if (key === 'wireless_charging_compatibility') {
          if (!Array.isArray(val) || val.length === 0) {
            setEditError(`${label} is required.`)
            setIsSubmittingEdit(false)
            return
          }
        } else if (key === 'maximum_supported_storage') {
          if (editStorage !== 'Not Compatible' && (!val || (typeof val === 'string' && !val.trim()))) {
            setEditError(`${label} is required.`)
            setIsSubmittingEdit(false)
            return
          }
        } else {
          if (!val || (typeof val === 'string' && !val.trim())) {
            setEditError(`${label} is required.`)
            setIsSubmittingEdit(false)
            return
          }
        }
      }
    }

    payload.compatible_charging_interface = editIsVisible('compatible_charging_interface') ? editCharging : 'Not Compatible'
    payload.storage_expansion_compatibility = editIsVisible('storage_expansion_compatibility') ? editStorage : 'Not Compatible'
    payload.maximum_supported_storage = editIsVisible('maximum_supported_storage') && editStorage !== 'Not Compatible' ? editMaxStorage : 'Not Compatible'
    payload.headphone_jack_compatibility = editIsVisible('headphone_jack_compatibility') ? editHeadphone : 'Not Compatible'
    payload.bluetooth_compatibility = editIsVisible('bluetooth_compatibility') ? editBluetooth : 'No'
    payload.wireless_charging_compatibility = editIsVisible('wireless_charging_compatibility') ? editWireless.join('+') : 'Not Compatible'
    payload.compatible_watch_case_size = editIsVisible('compatible_watch_case_size') ? editWatchCase : 'Not Compatible'

    try {
      await api.put(`/devices/devices/${editingDevice.id}/`, payload)
      setEditingDevice(null)
      refreshDevices()
    } catch (err: any) {
      console.error(err)
      const data = err.response?.data
      if (data) {
        const errorSource = (data.detail && typeof data.detail === 'object') ? data.detail : data
        if (typeof errorSource === 'object') {
          const firstErr = Object.entries(errorSource)
            .map(([field, msg]) => {
              if (field === 'error' || field === 'status_code') return null
              const cleanMsg = Array.isArray(msg)
                ? msg[0]
                : (typeof msg === 'object' && msg !== null ? JSON.stringify(msg) : msg)
              return `${field}: ${cleanMsg}`
            })
            .filter(Boolean)
            .join('\n')
          setEditError(firstErr || 'Failed to update device.')
        } else {
          setEditError(String(data))
        }
      } else {
        setEditError('Failed to update device. Please verify your fields and try again.')
      }
    } finally {
      setIsSubmittingEdit(false)
    }
  }

  const selectedTypeObj = deviceTypes.find((t: any) => t.id === addDeviceType)

  const handleSubmitDevice = async (e: React.FormEvent) => {
    e.preventDefault()
    setAddError('')
    setIsSubmitting(true)

    if (!addManufacturer) {
      setAddError('Manufacturer is required.')
      setIsSubmitting(false)
      return
    }
    if (!addName.trim()) {
      setAddError('Device Name is required.')
      setIsSubmitting(false)
      return
    }
    if (!addDeviceType) {
      setAddError('Device Type is required.')
      setIsSubmitting(false)
      return
    }
    if (!addLaunchDate) {
      setAddError('Launch Date is required.')
      setIsSubmitting(false)
      return
    }

    if (marketError(addMarket)) {
      setAddError(marketError(addMarket))
      setIsSubmitting(false)
      return
    }
    const payload: any = {
      manufacturer: addManufacturer,
      name: addName.trim(),
      device_type: addDeviceType,
      launch_date: formatLaunchDate(addLaunchDate),
      lifecycle_status: 'available',
      ...marketPayload(addMarket),
    }

    // Dynamic validation and payload based on device type compatibility_rules
    const normalized = normalizedRules(selectedTypeObj?.compatibility_rules)
    const rules: Record<string, any> = { ...normalized, maximum_supported_storage: normalized.memory_capacity }
    const isReq = (key: string) => rules[key]?.mode === 'required'
    const isVisible = (key: string) => (rules[key]?.mode || 'hidden') !== 'hidden'

    const FIELD_LABELS: Record<string, string> = {
      compatible_charging_interface: 'Charging Interface',
      storage_expansion_compatibility: 'Storage Expansion',
      maximum_supported_storage: 'Maximum Expansion',
      headphone_jack_compatibility: 'Headphone Jack',
      bluetooth_compatibility: 'Bluetooth Compatibility',
      wireless_charging_compatibility: 'Wireless Charging Compatibility',
      compatible_watch_case_size: 'Watch Case Size',
    }
    const FIELD_VALUES: Record<string, string | string[]> = {
      compatible_charging_interface: addCharging,
      storage_expansion_compatibility: addStorage,
      maximum_supported_storage: addMaxStorage,
      headphone_jack_compatibility: addHeadphone,
      bluetooth_compatibility: addBluetooth,
      wireless_charging_compatibility: addWireless,
      compatible_watch_case_size: addWatchCase,
    }

    for (const [key, label] of Object.entries(FIELD_LABELS)) {
      if (isReq(key)) {
        const val = FIELD_VALUES[key]
        if (key === 'wireless_charging_compatibility') {
          if (!Array.isArray(val) || val.length === 0) {
            setAddError(`${label} is required.`)
            setIsSubmitting(false)
            return
          }
        } else if (key === 'maximum_supported_storage') {
          if (addStorage !== 'Not Compatible' && (!val || (typeof val === 'string' && !val.trim()))) {
            setAddError(`${label} is required.`)
            setIsSubmitting(false)
            return
          }
        } else {
          if (!val || (typeof val === 'string' && !val.trim())) {
            setAddError(`${label} is required.`)
            setIsSubmitting(false)
            return
          }
        }
      }
    }

    payload.compatible_charging_interface = isVisible('compatible_charging_interface') ? addCharging : 'Not Compatible'
    payload.storage_expansion_compatibility = isVisible('storage_expansion_compatibility') ? addStorage : 'Not Compatible'
    payload.maximum_supported_storage = isVisible('maximum_supported_storage') && addStorage !== 'Not Compatible' ? addMaxStorage : 'Not Compatible'
    payload.headphone_jack_compatibility = isVisible('headphone_jack_compatibility') ? addHeadphone : 'Not Compatible'
    payload.bluetooth_compatibility = isVisible('bluetooth_compatibility') ? addBluetooth : 'No'
    payload.wireless_charging_compatibility = isVisible('wireless_charging_compatibility') ? addWireless.join('+') : 'Not Compatible'
    payload.compatible_watch_case_size = isVisible('compatible_watch_case_size') ? addWatchCase : 'Not Compatible'

    try {
      await api.post('/devices/devices/', payload)
      setShowAddModal(false)
      refreshDevices()
      // Reset form
      setAddManufacturer('')
      setAddName('')
      setAddDeviceType('')
      setAddLaunchDate('')
      setAddCharging('')
      setAddStorage('')
      setAddMaxStorage('')
      setAddHeadphone('')
      setAddBluetooth('')
      setAddWireless([])
      setAddWatchCase('')
    } catch (err: any) {
      console.error(err)
      const data = err.response?.data
      if (data) {
        const errorSource = (data.detail && typeof data.detail === 'object') ? data.detail : data
        if (typeof errorSource === 'object') {
          const firstErr = Object.entries(errorSource)
            .map(([field, msg]) => {
              if (field === 'error' || field === 'status_code') return null
              const cleanMsg = Array.isArray(msg)
                ? msg[0]
                : (typeof msg === 'object' && msg !== null ? JSON.stringify(msg) : msg)
              return `${field}: ${cleanMsg}`
            })
            .filter(Boolean)
            .join('\n')
          setAddError(firstErr || 'Failed to add device.')
        } else {
          setAddError(String(data))
        }
      } else {
        setAddError('Failed to add device. Please verify your fields and try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleDownloadTemplate = () => {
    window.open(`${api.defaults.baseURL}/devices/devices/import_template/`, '_blank')
  }

  const handleImportSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setImportErrors([])
    setImportErrorGeneral('')
    setImportSuccess('')
    setIsImporting(true)

    if (!importFile) {
      setImportErrorGeneral('Please select a CSV file to import.')
      setIsImporting(false)
      return
    }

    const formData = new FormData()
    formData.append('file', importFile)
    formData.append('import_mode', importMode)

    try {
      const resp = await api.post('/devices/devices/bulk_import/', formData, {
        headers: {
          'Content-Type': 'multipart/form-data'
        }
      })
      setImportSuccess(`Import completed successfully! Created: ${resp.data.created_count}, Updated: ${resp.data.updated_count}`)
      setImportFile(null)
      refreshDevices()
      setTimeout(() => {
        setShowImportModal(false)
        setImportSuccess('')
      }, 3000)
    } catch (err: any) {
      console.error(err)
      const data = err.response?.data
      if (data?.status === 'validation_failed' && Array.isArray(data.errors)) {
        setImportErrors(data.errors)
      } else if (data?.error) {
        setImportErrorGeneral(data.error)
      } else {
        setImportErrorGeneral('Failed to import file. Please check the columns and format.')
      }
    } finally {
      setIsImporting(false)
    }
  }

  // Helper: render a read-only field value box
  const ReadOnlyField = ({ children }: { children: React.ReactNode }) => (
    <Box
      sx={{
        px: 1.5,
        py: 1,
        bgcolor: 'action.hover',
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
        color: 'text.primary',
        fontSize: '0.8125rem',
        minHeight: 38,
        display: 'flex',
        alignItems: 'center',
      }}
    >
      {children}
    </Box>
  )

  const formatLaunchDate = (value: string) => {
    const parts = value.split('-')
    return parts.length === 3 ? `${parts[1]}/${parts[2]}/${parts[0]}` : value
  }

  return (
    <Box>
      {/* Hero: active section title + page actions (page title itself lives in the AppBar) */}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 2, flexWrap: 'wrap', mb: 2.5 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography component="h2" sx={{ fontSize: { xs: 18, md: 21 }, fontWeight: 650, letterSpacing: '-0.015em', lineHeight: 1.2, color: 'text.primary' }}>
            {tab === 'devices' ? 'All Devices' : 'My Portfolio'}
          </Typography>
          <Typography sx={{ fontSize: 13, color: 'text.secondary', mt: 0.5, maxWidth: 520 }}>
            All devices, features, and buyer portfolios
          </Typography>
        </Box>
        {(canManageDropdowns || canImportDevices) && (
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', '& .MuiButton-root': pillButtonSx }}>
            {canManageDropdowns && (
              <Button variant="outlined" size="small" startIcon={<SettingsIcon />} onClick={() => setShowDropdownModal(true)}>
                Manage Dropdown Values
              </Button>
            )}
            {canImportDevices && (
              <>
                <Button variant="outlined" size="small" onClick={() => { resetImportState(); setShowImportModal(true); }}>
                  Import Devices
                </Button>
                <Button variant="contained" size="small" startIcon={<AddIcon />} onClick={() => { resetAddState(); setShowAddModal(true); }}>
                  Add Device
                </Button>
              </>
            )}
          </Box>
        )}
      </Box>

      {/* Summary of the devices matching the current All Devices filters */}
      {!isFirstLoad && (
        <div className="dc-stats">
          <DeviceStat ink label="Devices" value={deviceStats.total.toLocaleString()} />
          <DeviceStat label="Available" value={deviceStats.available.toLocaleString()} tone="var(--green)" />
          <DeviceStat label="Launching" value={deviceStats.launching.toLocaleString()} tone="var(--amber)" />
          {isBuyer ? (
            <DeviceStat label="In My Portfolio" value={portfolioDeviceIds.size.toLocaleString()} tone="var(--accent)" />
          ) : (
            <>
              <DeviceStat label="Inactive" value={deviceStats.inactive.toLocaleString()} tone="var(--red)" />
              <DeviceStat label="EOL" value={deviceStats.eol.toLocaleString()} tone="var(--text-muted)" />
            </>
          )}
          <DeviceStat label="Manufacturers" value={deviceStats.manufacturers.toLocaleString()} />
        </div>
      )}

      {/* Only buyers have a second tab; a single pill would be noise for other roles */}
      {isBuyer && (
        <Tabs
          value={tab === 'devices' ? 0 : 1}
          onChange={(_, v) => setTab(v === 0 ? 'devices' : 'portfolio')}
          sx={pillTabsSx}
        >
          <Tab label="All Devices" />
          <Tab label="My Portfolio" />
        </Tabs>
      )}

      {tab === 'devices' && (
        <>
          <Paper variant="outlined" sx={toolbarSx}>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.25 }}>
              <SearchBar
                placeholder="Search by name, SKU, model..."
                value={search}
                onChange={e => setSearch(e.target.value)}
                sx={searchSx}
              />
              {!isFirstLoad && (
                <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'nowrap' }}>
                  <Box component="span" sx={{ fontWeight: 700, color: 'text.primary' }}>{totalDevices.toLocaleString()}</Box>{' '}
                  {totalDevices === 1 ? 'device' : 'devices'}
                </Typography>
              )}
              <Box sx={{ ml: 'auto' }} />
              <Box sx={viewToggleSx}>
                <Button onClick={() => setViewMode('cards')} aria-pressed={viewMode === 'cards'} startIcon={<GridViewIcon sx={{ fontSize: 14 }} />} sx={viewButtonSx(viewMode === 'cards')}>
                  Cards
                </Button>
                <Button onClick={() => setViewMode('table')} aria-pressed={viewMode === 'table'} startIcon={<ViewListIcon sx={{ fontSize: 14 }} />} sx={viewButtonSx(viewMode === 'table')}>
                  Table
                </Button>
              </Box>
            </Box>

            {/* Device type quick filters */}
            <Box role="group" aria-label="Device type" sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
              <Box component="button" type="button" aria-pressed={!filterType} onClick={() => setFilterType('')} sx={filterChipSx(!filterType)}>
                All Device Types
              </Box>
              {deviceTypes.map((t: any) => (
                <Box key={t.id} component="button" type="button" aria-pressed={filterType === t.id} onClick={() => setFilterType(filterType === t.id ? '' : t.id)} sx={filterChipSx(filterType === t.id)}>
                  {t.name}
                </Box>
              ))}
            </Box>

            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.25 }}>
              <FormControl size="small" sx={{ minWidth: 200, ...fieldSx }}>
                <Select
                  value={filterManufacturer}
                  onChange={e => setFilterManufacturer(e.target.value)}
                  displayEmpty
                >
                  <MenuItem value="">All Manufacturers</MenuItem>
                  {manufacturers.map((m: any) => (
                    <MenuItem key={m.id} value={m.id}>{m.name}</MenuItem>
                  ))}
                </Select>
              </FormControl>

              <FormControl size="small" sx={{ minWidth: 160, ...fieldSx }}>
                <Select
                  value={filterStatus}
                  onChange={e => setFilterStatus(e.target.value)}
                  displayEmpty
                >
                  <MenuItem value="">All Statuses</MenuItem>
                  <MenuItem value="available">Available</MenuItem>
                  {/* Buyers see a device only once it has launched. */}
                  {!isBuyer && <MenuItem value="launching">Launching</MenuItem>}
                  {!isBuyer && [
                    <MenuItem key="inactive" value="inactive">Inactive</MenuItem>,
                    <MenuItem key="eol" value="eol">EOL</MenuItem>,
                  ]}
                </Select>
              </FormControl>

              {(search || filterManufacturer || filterType || filterStatus) && (
                <Button
                  variant="text"
                  startIcon={<CloseIcon sx={{ fontSize: 14 }} />}
                  sx={{ ...pillButtonSx, color: 'text.secondary' }}
                  onClick={() => {
                    setSearch('')
                    setFilterManufacturer('')
                    setFilterType('')
                    setFilterStatus('')
                  }}
                >
                  Clear Filters
                </Button>
              )}
            </Box>
          </Paper>

          {viewMode === 'table' ? (

            <Paper variant="outlined" sx={{ borderRadius: '20px', overflow: 'hidden' }}>
              {isLoading ? (
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Device Name</TableCell>
                        <TableCell>Manufacturer</TableCell>
                        <TableCell>Type</TableCell>
                        <TableCell>Status</TableCell>
                        {isBuyer && <TableCell>Action</TableCell>}
                        <TableCell sx={{ width: 32 }} />
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {Array.from({ length: 8 }).map((_, i) => (
                        <TableRow key={i}>
                          <TableCell><Skeleton width="70%" /></TableCell>
                          <TableCell><Skeleton width="60%" /></TableCell>
                          <TableCell><Skeleton width="50%" /></TableCell>
                          <TableCell><Skeleton variant="rounded" width={72} height={24} /></TableCell>
                          {isBuyer && <TableCell><Skeleton variant="rounded" width={100} height={28} /></TableCell>}
                          <TableCell><Skeleton variant="circular" width={18} height={18} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              ) : devices.length === 0 ? (
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 6, gap: 1 }}>
                  <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
                  <Typography variant="body1">No devices found</Typography>
                  <Typography variant="body2" color="text.secondary">Import devices via CSV to get started</Typography>
                </Box>
              ) : (
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Device Name</TableCell>
                        <TableCell>Manufacturer</TableCell>
                        <TableCell>Type</TableCell>
                        <TableCell>Status</TableCell>
                        {isBuyer && <TableCell>Action</TableCell>}
                        <TableCell sx={{ width: 32 }} />
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {paginatedDevices.map((d: any) => {
                        const inPortfolio = portfolioDeviceIds.has(d.id)
                        const displayStatus = getDisplayStatus(d.lifecycle_status, d.launch_date)
                        return (
                          <TableRow
                            key={d.id}
                            hover={!!openDevice(d)}
                            sx={{ cursor: openDevice(d) ? 'pointer' : 'default' }}
                            onClick={openDevice(d)}
                          >
                            <TableCell sx={{ fontWeight: 500, color: 'text.primary' }}>{d.name}</TableCell>
                            <TableCell>{d.manufacturer_name ?? d.manufacturer}</TableCell>
                            <TableCell>{d.device_type_name ?? d.device_type}</TableCell>
                            <TableCell>
                              <StatusChip
                                status={displayStatus}
                                label={displayStatus === 'eol' ? 'EOL' : undefined}
                              />
                            </TableCell>
                            {isBuyer && (
                              <TableCell onClick={e => e.stopPropagation()}>
                                {inPortfolio ? (
                                  <Chip
                                    icon={<CheckIcon sx={{ fontSize: 14 }} />}
                                    label="In Portfolio"
                                    color="success"
                                    size="small"
                                    variant="filled"
                                  />
                                ) : (
                                  <Button variant="outlined" size="small" sx={{ py: 0.25, px: 1 }} onClick={() => handleAdd(d.id)}>
                                    Add to Portfolio
                                  </Button>
                                )}
                              </TableCell>
                            )}
                            <TableCell>
                              <ChevronRightIcon sx={{ fontSize: 18, color: 'text.disabled' }} />
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </Paper>
          ) : isLoading ? (
            <div className="dc-grid">
              {Array.from({ length: 9 }).map((_, i) => (
                <DeviceCardSkeleton key={i} withAction={isBuyer} />
              ))}
            </div>
          ) : devices.length === 0 ? (
            <Box sx={emptyStateSx}>
              <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
              <Typography variant="body1">No devices found</Typography>
              <Typography variant="body2" color="text.secondary">Import devices via CSV to get started</Typography>
            </Box>
          ) : (
            <div className="dc-grid">
              {paginatedDevices.map((d: any) => (
                <DeviceCard
                  key={d.id}
                  name={d.name}
                  manufacturer={d.manufacturer_name ?? d.manufacturer}
                  typeName={d.device_type_name ?? d.device_type}
                  status={getDisplayStatus(d.lifecycle_status, d.launch_date)}
                  launchDate={d.launch_date ? formatLaunchDate(d.launch_date) : null}
                  onOpen={openDevice(d)}
                  openLabel={isBuyer ? 'View products' : 'View details'}
                  brandLabel={d.market_scope === 'CARRIER_BUYER_SPECIFIC' ? (isBuyer ? `${d.market_owner_name} · Accessory support` : `Carrier: ${d.market_owner_name}`) : null}
                  showPortfolioAction={isBuyer}
                  inPortfolio={portfolioDeviceIds.has(d.id)}
                  onAddToPortfolio={() => handleAdd(d.id)}
                />
              ))}
            </div>
          )}
          <Pagination
            currentPage={devicePage}
            totalPages={totalDevicePages}
            totalItems={totalDevices}
            pageSize={50}
            onPageChange={setDevicePage}
            itemName="devices"
          />
        </>
      )}

      {tab === 'portfolio' && isBuyer && (
        <>
          <Paper variant="outlined" sx={toolbarSx}>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.25 }}>
              <SearchBar
                placeholder="Search by name, SKU, model..."
                value={portfolioSearch}
                onChange={e => setPortfolioSearch(e.target.value)}
                sx={searchSx}
              />
              <Typography sx={{ fontSize: 13, color: 'text.secondary', whiteSpace: 'nowrap' }}>
                <Box component="span" sx={{ fontWeight: 700, color: 'text.primary' }}>{totalPortfolioDevices.toLocaleString()}</Box>{' '}
                {totalPortfolioDevices === 1 ? 'device' : 'devices'}
              </Typography>
              <Box sx={{ ml: 'auto' }} />
              <Box sx={viewToggleSx}>
                <Button onClick={() => setViewMode('cards')} aria-pressed={viewMode === 'cards'} startIcon={<GridViewIcon sx={{ fontSize: 14 }} />} sx={viewButtonSx(viewMode === 'cards')}>
                  Cards
                </Button>
                <Button onClick={() => setViewMode('table')} aria-pressed={viewMode === 'table'} startIcon={<ViewListIcon sx={{ fontSize: 14 }} />} sx={viewButtonSx(viewMode === 'table')}>
                  Table
                </Button>
              </Box>
            </Box>

            {/* Device type quick filters */}
            <Box role="group" aria-label="Device type" sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
              <Box component="button" type="button" aria-pressed={!portfolioType} onClick={() => setPortfolioType('')} sx={filterChipSx(!portfolioType)}>
                All Device Types
              </Box>
              {deviceTypes.map((t: any) => (
                <Box key={t.id} component="button" type="button" aria-pressed={portfolioType === t.id} onClick={() => setPortfolioType(portfolioType === t.id ? '' : t.id)} sx={filterChipSx(portfolioType === t.id)}>
                  {t.name}
                </Box>
              ))}
            </Box>

            <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 1.25 }}>
              <FormControl size="small" sx={{ minWidth: 200, ...fieldSx }}>
                <Select
                  value={portfolioMfg}
                  onChange={e => setPortfolioMfg(e.target.value)}
                  displayEmpty
                >
                  <MenuItem value="">All Manufacturers</MenuItem>
                  {manufacturers.map((m: any) => (
                    <MenuItem key={m.id} value={m.id}>{m.name}</MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Box>
          </Paper>

          {viewMode === 'table' ? (

            <Paper variant="outlined" sx={{ borderRadius: '20px', overflow: 'hidden' }}>
              {(portfolio ?? []).length === 0 ? (
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 6, gap: 1 }}>
                  <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
                  <Typography variant="body1">Your portfolio is empty</Typography>
                  <Typography variant="body2" color="text.secondary">Add devices from the All Devices tab</Typography>
                </Box>
              ) : filteredMyDevices.length === 0 ? (
                <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 6, gap: 1 }}>
                  <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
                  <Typography variant="body1">No matching devices found</Typography>
                  <Typography variant="body2" color="text.secondary">Try clearing or adjusting your search filters</Typography>
                </Box>
              ) : (
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Device Name</TableCell>
                        <TableCell>Manufacturer</TableCell>
                        <TableCell>Type</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell>Added</TableCell>
                        <TableCell>Action</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {paginatedMyDevices.map((ref: any) => {
                        const displayStatus = getDisplayStatus(ref.device_status, ref.device_launch_date)
                        return (
                          <TableRow key={ref.id} hover>
                            <TableCell>
                              <Tooltip title="View device details">
                                <Typography
                                  component="span"
                                  variant="body2"
                                  sx={{
                                    color: 'primary.main',
                                    fontWeight: 500,
                                    cursor: 'pointer',
                                    textDecoration: 'underline',
                                    textUnderlineOffset: '2px',
                                    '&:hover': { opacity: 0.8 },
                                  }}
                                  onClick={() => handlePortfolioDeviceClick(ref)}
                                >
                                  {ref.device_name}
                                </Typography>
                              </Tooltip>
                            </TableCell>
                            <TableCell>{ref.device_manufacturer}</TableCell>
                            <TableCell>{ref.device_type ?? '\u2014'}</TableCell>
                            <TableCell>
                              <StatusChip
                                status={displayStatus || 'available'}
                                label={displayStatus === 'eol' ? 'EOL' : undefined}
                              />
                            </TableCell>
                            <TableCell>
                              <Typography variant="caption">{formatDate(ref.created_at)}</Typography>
                            </TableCell>
                            <TableCell>
                              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                                {ref.active_flag && ref.has_accessories && (
                                  <Button
                                    variant="contained"
                                    size="small"
                                    onClick={() => navigate(`/catalog?tab=projection&compat_device_id=${ref.device}`)}
                                  >
                                    View Products
                                  </Button>
                                )}
                                {ref.active_flag ? (
                                  <Button
                                    variant="outlined"
                                    color="error"
                                    size="small"
                                    startIcon={<DeleteIcon sx={{ fontSize: 14 }} />}
                                    onClick={() => handleRemoveClick(ref.device, ref.device_name)}
                                  >
                                    Remove
                                  </Button>
                                ) : (
                                  <Button variant="outlined" size="small" onClick={() => handleAdd(ref.device)}>
                                    Add back
                                  </Button>
                                )}
                              </Box>
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </Paper>
          ) : (portfolio ?? []).length === 0 ? (
            <Box sx={emptyStateSx}>
              <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
              <Typography variant="body1">Your portfolio is empty</Typography>
              <Typography variant="body2" color="text.secondary">Add devices from the All Devices tab</Typography>
            </Box>
          ) : filteredMyDevices.length === 0 ? (
            <Box sx={emptyStateSx}>
              <SmartphoneIcon sx={{ fontSize: 40, color: 'text.disabled' }} />
              <Typography variant="body1">No matching devices found</Typography>
              <Typography variant="body2" color="text.secondary">Try clearing or adjusting your search filters</Typography>
            </Box>
          ) : (
            <div className="dc-grid">
              {paginatedMyDevices.map((ref: any) => (
                <PortfolioDeviceCard
                  key={ref.id}
                  name={ref.device_name}
                  manufacturer={ref.device_manufacturer}
                  typeName={ref.device_type}
                  status={getDisplayStatus(ref.device_status, ref.device_launch_date) || 'available'}
                  addedDate={formatDate(ref.created_at)}
                  active={!!ref.active_flag}
                  canViewProducts={!!(ref.active_flag && ref.has_accessories && ref.accessory_support?.allowed !== false)}
                  brandLabel={ref.market_scope === 'CARRIER_BUYER_SPECIFIC' ? ref.market_owner_name : null}
                  notice={ref.active_flag && ref.accessory_support?.allowed === false ? `Not eligible for accessories: ${ref.accessory_support.reason}` : null}
                  onOpen={() => handlePortfolioDeviceClick(ref)}
                  onViewProducts={() => navigate(`/catalog?tab=projection&compat_device_id=${ref.device}`)}
                  onRemove={() => handleRemoveClick(ref.device, ref.device_name)}
                  onAddBack={() => handleAdd(ref.device)}
                />
              ))}
            </div>
          )}
          <Pagination
            currentPage={portfolioPage}
            totalPages={totalPortfolioPages}
            totalItems={totalPortfolioDevices}
            pageSize={50}
            onPageChange={setPortfolioPage}
            itemName="devices"
          />
        </>
      )}

      {/* Remove Confirmation Dialog */}
      <Dialog
        open={!!confirmRemoveId}
        onClose={() => { setConfirmRemoveId(null); setConfirmRemoveName(''); }}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle>Confirm Removal</DialogTitle>
        <DialogContent>
          <Box sx={{ textAlign: 'center', py: 1.5 }}>
            <ErrorOutlineIcon sx={{ fontSize: 40, color: 'error.main', mb: 1.5 }} />
            <Typography variant="subtitle1" gutterBottom>
              Are you sure you want to remove this device from your My Portfolio?
            </Typography>
            {confirmRemoveName && (
              <Typography variant="body2" color="text.secondary">
                <strong>{confirmRemoveName}</strong> will be removed from your portfolio.
              </Typography>
            )}
          </Box>
        </DialogContent>
        <DialogActions sx={{ justifyContent: 'center', gap: 1.5, pb: 2 }}>
          <Button variant="outlined" onClick={() => { setConfirmRemoveId(null); setConfirmRemoveName(''); }}>
            Cancel
          </Button>
          <Button variant="contained" color="error" onClick={handleConfirmRemove}>
            Remove
          </Button>
        </DialogActions>
      </Dialog>

      {/* Add Device Dialog */}
      <Dialog
        open={showAddModal}
        onClose={() => setShowAddModal(false)}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Add New Device</DialogTitle>
        <form onSubmit={handleSubmitDevice}>
          <DialogContent dividers>
            {addError && (
              <Alert severity="error" icon={<ErrorOutlineIcon />} sx={{ mb: 2, whiteSpace: 'pre-wrap' }}>
                {addError}
              </Alert>
            )}
            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.75 }}>
              <FormControl size="small" fullWidth>
                <InputLabel>Manufacturer *</InputLabel>
                <Select
                  value={addManufacturer}
                  onChange={e => setAddManufacturer(e.target.value)}
                  label="Manufacturer *"
                >
                  {activeManufacturers.map((m: any) => (
                    <MenuItem key={m.id} value={m.id}>{m.name}</MenuItem>
                  ))}
                </Select>
              </FormControl>

              <TextField
                size="small"
                label="Device Name *"
                placeholder="e.g. iPhone 16 Pro"
                value={addName}
                onChange={e => setAddName(e.target.value)}
              />

              <FormControl size="small" fullWidth>
                <InputLabel>Device Type *</InputLabel>
                <Select
                  value={addDeviceType}
                  onChange={e => setAddDeviceType(e.target.value)}
                  label="Device Type *"
                >
                  {activeDeviceTypes.map((t: any) => (
                    <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>
                  ))}
                </Select>
              </FormControl>

              <TextField
                size="small"
                label="Launch Date *"
                type="date"
                value={addLaunchDate}
                onChange={e => setAddLaunchDate(e.target.value)}
                slotProps={{ inputLabel: { shrink: true } }}
              />

              {/* Dynamic compatibility fields based on device type rules */}
              {selectedTypeObj?.compatibility_rules && Object.keys(selectedTypeObj.compatibility_rules).some(
                k => (selectedTypeObj.compatibility_rules[k]?.mode || 'hidden') !== 'hidden'
              ) && (
                <Box sx={{ gridColumn: 'span 2' }}>
                  <Divider sx={{ my: 1 }} />
                </Box>
              )}

              <Box sx={{ gridColumn: '1 / -1' }}><CompatibilityFields
                rules={selectedTypeObj?.compatibility_rules || {}} deviceType={selectedTypeObj?.code}
                values={{ compatible_charging_interface: addCharging, headphone_jack_compatibility: addHeadphone, bluetooth_compatibility: addBluetooth,
                  wireless_charging_compatibility: addWireless.join('+'), storage_expansion_compatibility: addStorage,
                  memory_capacity: addMaxStorage, compatible_watch_case_size: addWatchCase }}
                onChange={(field, value) => {
                  const setters: Record<string, (value: string) => void> = { compatible_charging_interface: setAddCharging, headphone_jack_compatibility: setAddHeadphone,
                    bluetooth_compatibility: setAddBluetooth, wireless_charging_compatibility: value => setAddWireless(value.split('+').filter(Boolean)),
                    storage_expansion_compatibility: setAddStorage, memory_capacity: setAddMaxStorage, compatible_watch_case_size: setAddWatchCase }
                  setters[field]?.(value)
                }} /></Box>
              <Box sx={{ gridColumn: '1 / -1' }}><DeviceMarketFields value={addMarket} onChange={setAddMarket} /></Box>
            </Box>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setShowAddModal(false)} disabled={isSubmitting}>
              Cancel
            </Button>
            <Button type="submit" variant="contained" disabled={isSubmitting}>
              {isSubmitting ? 'Saving...' : 'Add Device'}
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Import Dialog */}
      <Dialog
        open={showImportModal}
        onClose={() => { setShowImportModal(false); resetImportState(); }}
        maxWidth="sm"
        fullWidth
      >
        <DialogTitle>Import Devices</DialogTitle>
        <form onSubmit={handleImportSubmit}>
          <DialogContent dividers>
            {importErrorGeneral && (
              <Alert severity="error" icon={<ErrorOutlineIcon />} sx={{ mb: 2 }}>
                {importErrorGeneral}
              </Alert>
            )}
            {importSuccess && (
              <Alert severity="success" icon={<CheckIcon />} sx={{ mb: 2 }}>
                {importSuccess}
              </Alert>
            )}

            <Box sx={{ mb: 2.25 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 0.75 }}>
                <Typography variant="subtitle2">Device Import Template</Typography>
                <Button
                  variant="outlined"
                  size="small"
                  startIcon={<DownloadIcon sx={{ fontSize: 14 }} />}
                  onClick={handleDownloadTemplate}
                >
                  Download Template
                </Button>
              </Box>
              <Typography variant="caption" color="text.secondary">
                Download the Device Import template (Excel) with dropdown-validated columns for manufacturers, device types, and compatibility fields.
              </Typography>
            </Box>

            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.75 }}>
              <FormControl size="small" fullWidth>
                <InputLabel>Import Mode *</InputLabel>
                <Select
                  value={importMode}
                  onChange={e => setImportMode(e.target.value)}
                  label="Import Mode *"
                >
                  <MenuItem value="Create New Only">Create New Only</MenuItem>
                  <MenuItem value="Update Existing">Update Existing</MenuItem>
                  <MenuItem value="Upsert">Upsert (Create & Update)</MenuItem>
                </Select>
              </FormControl>

              <Box>
                <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Select CSV File *</Typography>
                <input
                  ref={importFileRef}
                  type="file"
                  accept=".csv,.xlsx,.xls"
                  hidden
                  onChange={e => setImportFile(e.target.files?.[0] || null)}
                />
                <Button
                  variant="outlined"
                  size="small"
                  fullWidth
                  onClick={() => importFileRef.current?.click()}
                  sx={{ justifyContent: 'flex-start', textTransform: 'none', color: importFile ? 'text.primary' : 'text.secondary', fontWeight: 400 }}
                >
                  {importFile ? importFile.name : 'Choose CSV file...'}
                </Button>
              </Box>
            </Box>

            {importErrors.length > 0 && (
              <Box sx={{ mt: 2.5 }}>
                <Box sx={{ display: 'flex', gap: 0.75, alignItems: 'center', mb: 1 }}>
                  <ErrorOutlineIcon sx={{ fontSize: 16, color: 'error.main' }} />
                  <Typography variant="subtitle2" color="error">
                    Import Validation Failed ({importErrors.length} Errors Found)
                  </Typography>
                </Box>
                <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 200 }}>
                  <Table size="small" stickyHeader>
                    <TableHead>
                      <TableRow>
                        <TableCell sx={{ width: 50, fontWeight: 600 }}>Row</TableCell>
                        <TableCell sx={{ width: 140, fontWeight: 600 }}>Column</TableCell>
                        <TableCell sx={{ width: 130, fontWeight: 600 }}>Submitted Value</TableCell>
                        <TableCell sx={{ fontWeight: 600 }}>Error Message</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {importErrors.map((err, i) => (
                        <TableRow key={i} hover>
                          <TableCell sx={{ fontWeight: 600 }}>{err.row}</TableCell>
                          <TableCell sx={{ color: 'text.primary' }}>{err.column}</TableCell>
                          <TableCell sx={{ fontFamily: MONO_FONT, fontSize: '0.6875rem' }}>
                            {err.submitted_value || <Typography component="span" variant="caption" color="text.disabled">[empty]</Typography>}
                          </TableCell>
                          <TableCell sx={{ color: 'error.main' }}>{err.error_message}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            )}
          </DialogContent>
          <DialogActions>
            <Button
              onClick={() => { setShowImportModal(false); resetImportState(); }}
              disabled={isImporting}
            >
              Cancel
            </Button>
            <Button type="submit" variant="contained" disabled={isImporting || !importFile}>
              {isImporting ? 'Importing...' : 'Start Import'}
            </Button>
          </DialogActions>
        </form>
      </Dialog>

      {/* Dropdown Manager Dialog */}
      <Dialog
        open={showDropdownModal}
        onClose={() => { setShowDropdownModal(false); setEditingTypeConfig(null); setDropdownSection('taxonomy'); }}
        maxWidth="md"
        fullWidth
        slotProps={{ paper: { sx: { maxHeight: '90vh' } } }}
      >
        <DialogTitle>
          {editingTypeConfig ? 'Configure Device Type Rules' : 'Manage Dropdown Values'}
        </DialogTitle>
        <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {!editingTypeConfig && <Tabs value={dropdownSection} onChange={(_, value) => {
            setDropdownSection(value)
            setManageField(value === 'types' ? 'device_type' : 'manufacturer')
            setNewDropdownValue('')
            setDropdownError(null)
          }} variant="scrollable" scrollButtons="auto" sx={{ flexShrink: 0 }}>
            <Tab value="taxonomy" label="Device Manufacturers" />
            <Tab value="types" label="Device Types & Compatibility Rules" />
            {isCixciAdmin && <Tab value="compatibility" label="Compatibility Values" />}
          </Tabs>}
          {dropdownError && (
            <Alert severity="error" icon={<ErrorOutlineIcon />}>
              {dropdownError}
            </Alert>
          )}

          {editingTypeConfig ? (
            <form onSubmit={handleSaveTypeConfig} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <Typography variant="subtitle2" color="text.secondary">
                Configuring Rules for: <Typography component="span" color="primary.main" sx={{ fontWeight: 600 }}>{editingTypeConfig.name}</Typography>
              </Typography>

              <FormControl size="small" fullWidth>
                <InputLabel>Status</InputLabel>
                <Select
                  value={typeConfigStatus}
                  onChange={e => setTypeConfigStatus(e.target.value)}
                  label="Status"
                >
                  <MenuItem value="active">Active</MenuItem>
                  <MenuItem value="setup_required">Setup Required</MenuItem>
                  <MenuItem value="inactive">Inactive</MenuItem>
                </Select>
              </FormControl>

              <FormControlLabel
                control={
                  <Checkbox
                    checked={typeConfigAutoMappingEligible}
                    onChange={e => setTypeConfigAutoMappingEligible(e.target.checked)}
                    size="small"
                  />
                }
                label={<Typography variant="body2" color="text.secondary">Eligible for Auto-Mapping Remap</Typography>}
              />

              <Box>
                <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Supported Accessory Categories</Typography>
                <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1, mt: 0.5 }}>
                  {categories.map((cat: string) => {
                    const checked = typeConfigSupportedCategories.includes(cat)
                    return (
                      <FormControlLabel
                        key={cat}
                        control={
                          <Checkbox
                            size="small"
                            checked={checked}
                            onChange={e => {
                              if (e.target.checked) {
                                setTypeConfigSupportedCategories([...typeConfigSupportedCategories, cat])
                              } else {
                                setTypeConfigSupportedCategories(typeConfigSupportedCategories.filter(x => x !== cat))
                              }
                            }}
                          />
                        }
                        label={<Typography variant="body2">{cat}</Typography>}
                      />
                    )
                  })}
                </Box>
              </Box>

              <Box>
                <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Device Compatibility Rules</Typography>
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mt: 0.75 }}>
                  {[
                    { value: 'compatible_charging_interface', label: 'Charging Interface' },
                    { value: 'storage_expansion_compatibility', label: 'Storage Expansion' },
                    { value: 'maximum_supported_storage', label: 'Max Supported Storage' },
                    { value: 'headphone_jack_compatibility', label: 'Headphone Jack' },
                    { value: 'bluetooth_compatibility', label: 'Bluetooth' },
                    { value: 'wireless_charging_compatibility', label: 'Wireless Charging' },
                    { value: 'compatible_watch_case_size', label: 'Watch Case Size' },
                  ].map(opt => {
                    const rule = typeConfigRules[opt.value] || { mode: 'hidden' }
                    return (
                      <Paper
                        key={opt.value}
                        variant="outlined"
                        sx={{ p: 1, bgcolor: 'action.hover' }}
                      >
                        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <Typography variant="body2" sx={{ fontWeight: 555 }}>{opt.label}</Typography>
                          <Select
                            size="small"
                            value={rule.mode}
                            onChange={e => {
                              setTypeConfigRules({
                                ...typeConfigRules,
                                [opt.value]: { ...rule, mode: e.target.value }
                              })
                            }}
                            sx={{ fontSize: '0.75rem', height: 28 }}
                          >
                            <MenuItem value="hidden">Hidden</MenuItem>
                            <MenuItem value="required">Required</MenuItem>
                            <MenuItem value="optional">Optional</MenuItem>
                            <MenuItem value="defaulted">Defaulted</MenuItem>
                            <MenuItem value="conditional">Conditional</MenuItem>
                          </Select>
                        </Box>
                        {rule.mode === 'defaulted' && (
                          <Box sx={{ mt: 0.75, display: 'flex', alignItems: 'center', gap: 1 }}>
                            <Typography variant="caption" color="text.secondary">Default Value:</Typography>
                            <TextField
                              size="small"
                              value={rule.default_value || rule.default || ''}
                              onChange={e => {
                                setTypeConfigRules({
                                  ...typeConfigRules,
                                  [opt.value]: { ...rule, default_value: e.target.value }
                                })
                              }}
                              placeholder="Enter default value..."
                              sx={{ flex: 1 }}
                              slotProps={{ input: { sx: { fontSize: '0.75rem', height: 28 } } }}
                            />
                          </Box>
                        )}
                        {rule.mode === 'conditional' && <Box sx={{ mt: 1, display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                          <TextField select size="small" label="Condition Field" value={rule.condition_field || ''} sx={{ minWidth: 190 }}
                            onChange={event => setTypeConfigRules({ ...typeConfigRules, [opt.value]: { ...rule, condition_field: event.target.value, condition_values: [] } })}>
                            {Object.entries(COMPATIBILITY_LABELS).filter(([field]) => field !== opt.value).map(([field, label]) => <MenuItem key={field} value={field}>{label}</MenuItem>)}
                          </TextField>
                          <TextField size="small" label="Condition Values (comma separated)" value={(rule.condition_values || []).join(', ')}
                            onChange={event => setTypeConfigRules({ ...typeConfigRules, [opt.value]: { ...rule, condition_values: event.target.value.split(',').map(value => value.trim()).filter(Boolean) } })} />
                        </Box>}
                      </Paper>
                    )
                  })}
                </Box>
              </Box>

              <Box sx={{ display: 'flex', justifyContent: 'flex-end', gap: 1.25, mt: 1.5, pt: 1.5, borderTop: 1, borderColor: 'divider' }}>
                <Button variant="outlined" onClick={() => setEditingTypeConfig(null)}>
                  Cancel
                </Button>
                <Button type="submit" variant="contained">
                  Save Rules
                </Button>
              </Box>
            </form>
          ) : dropdownSection === 'compatibility' && isCixciAdmin ? (
            <CompatibilityValuesManager />
          ) : (
            <>
              <Typography variant="body2" color="text.secondary">
                {manageField === 'manufacturer' ? 'Manage manufacturer names used by the Device Catalog.' : 'Manage device types and configure each type’s compatibility entry rules.'}
              </Typography>

              <Box component="form" onSubmit={handleAddDropdownValue} sx={{ display: 'flex', gap: 1, mb: 0.5 }}>
                <TextField
                  size="small"
                  label={manageField === 'manufacturer' ? 'Manufacturer Name' : 'Device Type Name'}
                  placeholder={`Add new ${manageField === 'manufacturer' ? 'manufacturer' : 'device type'}...`}
                  value={newDropdownValue}
                  onChange={e => setNewDropdownValue(e.target.value)}
                  sx={{ flex: 1 }}
                />
                <Button type="submit" variant="contained" disabled={addingDropdownValue || !newDropdownValue.trim()}>
                  {addingDropdownValue ? 'Adding...' : 'Add Value'}
                </Button>
              </Box>

              <Paper ref={dropdownListRef} variant="outlined" aria-label={manageField === 'manufacturer' ? 'Configured Manufacturers' : 'Configured Device Types'} sx={{ flexShrink: 0, overflow: 'auto', maxHeight: '45vh', minHeight: 100 }}>
                {(manageField === 'manufacturer' ? manufacturers : deviceTypes).length === 0 ? (
                  <Box sx={{ p: 3, textAlign: 'center' }}>
                    <Typography variant="body2" color="text.secondary">No values configured.</Typography>
                  </Box>
                ) : (
                  <Box sx={{ display: 'flex', flexDirection: 'column' }}>
                    {(manageField === 'manufacturer' ? manufacturers : deviceTypes).map((item: any) => (
                      <Box
                        key={item.id}
                        sx={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          px: 1.5,
                          py: 1.25,
                          borderBottom: 1,
                          borderColor: 'divider',
                        }}
                      >
                        <Box sx={{ minWidth: 0, flex: 1, mr: 1 }}>
                          <Typography variant="body2" sx={{ fontWeight: 555, overflowWrap: 'anywhere' }}>
                            {item.name}
                          </Typography>
                          {!item.is_active && (
                            <Typography variant="caption" color="text.disabled">Inactive</Typography>
                          )}
                        </Box>
                        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                          {manageField === 'device_type' && (
                            <Button size="small" startIcon={<SettingsIcon />} onClick={() => setEditingTypeConfig(item)}>Configure Rules</Button>
                          )}
                          <Button
                            size="small"
                            sx={{ fontSize: '0.6875rem', minWidth: 'auto', px: 0.5, color: 'text.secondary' }}
                            onClick={async () => {
                              try {
                                if (manageField === 'manufacturer') {
                                  await api.patch(`/devices/manufacturers/${item.id}/`, { is_active: !item.is_active })
                                  refetchManufacturers()
                                } else {
                                  await api.patch(`/devices/types/${item.id}/`, {
                                    is_active: !item.is_active,
                                    status: !item.is_active ? 'active' : 'inactive'
                                  })
                                  refetchTypes()
                                }
                              } catch (err: any) {
                                setDropdownError(parseApiError(err, 'Failed to toggle status.'))
                              }
                            }}
                          >
                            {item.is_active ? 'Deactivate' : 'Activate'}
                          </Button>
                          <Tooltip title="Delete">
                            <IconButton
                              size="small"
                              color="error"
                              onClick={() => handleDeleteDropdownValue(item.id)}
                            >
                              <DeleteIcon sx={{ fontSize: 16 }} />
                            </IconButton>
                          </Tooltip>
                        </Box>
                      </Box>
                    ))}
                  </Box>
                )}
              </Paper>

              <Box sx={{ display: 'flex', justifyContent: 'flex-end', mt: 1, pt: 1.5, borderTop: 1, borderColor: 'divider' }}>
                <Button variant="outlined" onClick={() => setShowDropdownModal(false)}>
                  Close
                </Button>
              </Box>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Edit / Detail Dialog */}
      <Dialog
        open={!!editingDevice}
        onClose={() => setEditingDevice(null)}
        aria-labelledby="device-details-history-title"
        maxWidth="lg"
        fullWidth
        slotProps={{ paper: { sx: {
          height: '90dvh',
          maxHeight: '90dvh',
          minWidth: 0,
          '& .MuiDialogContent-root': { minHeight: 0, minWidth: 0 },
          '& .MuiDialogActions-root': { flexShrink: 0 },
        } } }}
      >
        <DialogTitle id="device-details-history-title" sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          Device Details & History
          <IconButton size="small" onClick={() => setEditingDevice(null)}>
            <CloseIcon />
          </IconButton>
        </DialogTitle>

        {/* Modal Tabs */}
        <Box sx={{ borderBottom: 1, borderColor: 'divider', px: 2.5 }}>
          <Tabs
            value={editTab === 'details' ? 0 : editTab === 'compatibility' ? 1 : editTab === 'products' ? 2 : 3}
            onChange={(_, v) => {
              const tabs: ('details' | 'compatibility' | 'products' | 'audit')[] = ['details', 'compatibility', 'products', 'audit']
              setEditTab(tabs[v])
            }}
            variant="scrollable"
            scrollButtons="auto"
          >
            <Tab label={isCixciAdmin ? 'Edit Details' : 'View Details'} />
            <Tab label="Device Compatibility" />
            {!isBuyer && <Tab label="Compatible Products" />}
            {!isBuyer && <Tab label="Audit History" />}
          </Tabs>
        </Box>

        {editTab === 'details' ? (
          <form onSubmit={handleUpdateDevice} style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
            <DialogContent dividers>
              {editError && (
                <Alert severity="error" icon={<ErrorOutlineIcon />} sx={{ mb: 2, whiteSpace: 'pre-wrap' }}>
                  {editError}
                </Alert>
              )}
              <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.75 }}>
                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Manufacturer *</Typography>
                  {isCixciAdmin ? (
                    <FormControl size="small" fullWidth>
                      <Select
                        value={editManufacturer}
                        onChange={e => setEditManufacturer(e.target.value)}
                        displayEmpty
                      >
                        <MenuItem value="">Select Manufacturer</MenuItem>
                        {manufacturers.map((m: any) => (
                          <MenuItem key={m.id} value={m.id}>{m.name}</MenuItem>
                        ))}
                      </Select>
                    </FormControl>
                  ) : (
                    <ReadOnlyField>{editingDevice?.manufacturer_name}</ReadOnlyField>
                  )}
                </Box>

                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Device Name *</Typography>
                  {isCixciAdmin ? (
                    <TextField
                      size="small"
                      fullWidth
                      value={editName}
                      onChange={e => setEditName(e.target.value)}
                    />
                  ) : (
                    <ReadOnlyField>{editingDevice?.name}</ReadOnlyField>
                  )}
                </Box>

                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Device Type *</Typography>
                  {isCixciAdmin ? (
                    <FormControl size="small" fullWidth>
                      <Select
                        value={editDeviceType}
                        onChange={e => setEditDeviceType(e.target.value)}
                        displayEmpty
                      >
                        <MenuItem value="">Select Device Type</MenuItem>
                        {deviceTypes.map((t: any) => (
                          <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>
                        ))}
                      </Select>
                    </FormControl>
                  ) : (
                    <ReadOnlyField>{editingDevice?.device_type_name}</ReadOnlyField>
                  )}
                </Box>

                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Launch Date</Typography>
                  {isCixciAdmin ? (
                    <TextField
                      size="small"
                      fullWidth
                      type="date"
                      value={editLaunchDate}
                      onChange={e => setEditLaunchDate(e.target.value)}
                      slotProps={{ inputLabel: { shrink: true } }}
                    />
                  ) : (
                    <ReadOnlyField>
                      {editingDevice?.launch_date ? (
                        editingDevice.launch_date.match(/^\d{4}-\d{2}-\d{2}$/)
                          ? editingDevice.launch_date.replace(/^(\d{4})-(\d{2})-(\d{2})$/, '$2-$3-$1')
                          : editingDevice.launch_date
                      ) : 'N/A'}
                    </ReadOnlyField>
                  )}
                </Box>

                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Lifecycle Status</Typography>
                  {isCixciAdmin ? (
                    <FormControl size="small" fullWidth>
                      <Select
                        value={editStatus}
                        onChange={e => setEditStatus(e.target.value)}
                      >
                        <MenuItem value="available">Available</MenuItem>
                        <MenuItem value="launching">Launching</MenuItem>
                        <MenuItem value="inactive">Inactive</MenuItem>
                        <MenuItem value="eol">EOL</MenuItem>
                      </Select>
                    </FormControl>
                  ) : (
                    <ReadOnlyField>
                      {(() => {
                        const display = getDisplayStatus(editingDevice?.lifecycle_status, editingDevice?.launch_date)
                        if (display === 'eol') return 'EOL'
                        return display ? display.charAt(0).toUpperCase() + display.slice(1) : 'Unknown'
                      })()}
                    </ReadOnlyField>
                  )}
                </Box>

                {/* Extra identity fields for buyer view */}
                {!isCixciAdmin && (
                  <>
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>SKU</Typography>
                      <ReadOnlyField>{editingDevice?.sku || 'N/A'}</ReadOnlyField>
                    </Box>
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Model Number</Typography>
                      <ReadOnlyField>{editingDevice?.model_number || 'N/A'}</ReadOnlyField>
                    </Box>
                    {editingDevice?.announced_date && (
                      <Box>
                        <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Announced Date</Typography>
                        <ReadOnlyField>{editingDevice.announced_date}</ReadOnlyField>
                      </Box>
                    )}
                    {editingDevice?.release_date && (
                      <Box>
                        <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>Release Date</Typography>
                        <ReadOnlyField>{editingDevice.release_date}</ReadOnlyField>
                      </Box>
                    )}
                    {editingDevice?.eol_date && (
                      <Box>
                        <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>EOL Date</Typography>
                        <ReadOnlyField>{editingDevice.eol_date}</ReadOnlyField>
                      </Box>
                    )}
                  </>
                )}

                {/* Dynamic compatibility fields — admin only in details tab */}
              <Box sx={{ gridColumn: '1 / -1' }}><CompatibilityFields
                rules={selectedEditTypeObj?.compatibility_rules || {}} deviceType={selectedEditTypeObj?.code}
                values={{ compatible_charging_interface: editCharging, headphone_jack_compatibility: editHeadphone, bluetooth_compatibility: editBluetooth,
                  wireless_charging_compatibility: editWireless.join('+'), storage_expansion_compatibility: editStorage,
                  memory_capacity: editMaxStorage, compatible_watch_case_size: editWatchCase }}
                onChange={(field, value) => {
                  const setters: Record<string, (value: string) => void> = { compatible_charging_interface: setEditCharging, headphone_jack_compatibility: setEditHeadphone,
                    bluetooth_compatibility: setEditBluetooth, wireless_charging_compatibility: value => setEditWireless(value.split('+').filter(Boolean)),
                    storage_expansion_compatibility: setEditStorage, memory_capacity: setEditMaxStorage, compatible_watch_case_size: setEditWatchCase }
                  setters[field]?.(value)
                }} /></Box>
              <Box sx={{ gridColumn: '1 / -1' }}>
                {isCixciAdmin ? (
                  <DeviceMarketFields key={editingDevice?.id} value={editMarket} onChange={setEditMarket} deviceId={editingDevice?.id} />
                ) : editingDevice?.market_scope === 'CARRIER_BUYER_SPECIFIC' && (
                  <Alert severity="info">
                    <strong>{editingDevice.market_owner_name}-branded device.</strong> Available for accessory support: you can sell its
                    compatible accessories. CIXCI does not offer this device itself for sale.
                  </Alert>
                )}
              </Box>
              </Box>
            </DialogContent>
            <DialogActions>
              <Button onClick={() => setEditingDevice(null)}>
                Close
              </Button>
              {isCixciAdmin && (
                <Button type="submit" variant="contained" disabled={isSubmittingEdit}>
                  {isSubmittingEdit ? 'Saving...' : 'Save Changes'}
                </Button>
              )}
            </DialogActions>
          </form>
        ) : editTab === 'compatibility' ? (
          <>
            <DialogContent dividers>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                Hardware compatibility specifications for this device.{' '}
                {!isCixciAdmin && <span>These fields are managed by CIXCI administrators.</span>}
              </Typography>

              <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.75 }}>
                {(() => {
                  const roRules = selectedEditTypeObj?.compatibility_rules || {}
                  const roVisible = (k: string) => (roRules[k]?.mode || 'hidden') !== 'hidden'
                  const roFields: Array<{ key: string; label: string; getValue: () => string; span2?: boolean }> = [
                    { key: 'compatible_charging_interface', label: 'Charging Interface', getValue: () => editingDevice?.compatible_charging_interface || 'Not Compatible' },
                    { key: 'storage_expansion_compatibility', label: 'Storage Expansion', getValue: () => editingDevice?.storage_expansion_compatibility || 'Not Compatible' },
                    { key: 'maximum_supported_storage', label: 'Maximum Supported Storage', getValue: () => editingDevice?.maximum_supported_storage || 'Not Compatible' },
                    { key: 'headphone_jack_compatibility', label: 'Headphone Jack', getValue: () => editingDevice?.headphone_jack_compatibility || 'Not Compatible' },
                    { key: 'bluetooth_compatibility', label: 'Bluetooth Compatibility', getValue: () => editingDevice?.bluetooth_compatibility || 'N/A' },
                    { key: 'wireless_charging_compatibility', label: 'Wireless Charging Compatibility', getValue: () => parseWirelessCharging(editingDevice?.wireless_charging_compatibility).join(', ') || 'Not Compatible', span2: true },
                    { key: 'compatible_watch_case_size', label: 'Watch Case Size', getValue: () => editingDevice?.compatible_watch_case_size || 'Not Compatible' },
                  ]
                  const visible = roFields.filter(f => {
                    if (f.key === 'maximum_supported_storage') {
                      return roVisible(f.key) && editingDevice?.storage_expansion_compatibility && editingDevice.storage_expansion_compatibility !== 'Not Compatible'
                    }
                    return roVisible(f.key)
                  })
                  if (visible.length === 0) {
                    return (
                      <Box sx={{ gridColumn: 'span 2', py: 3, textAlign: 'center' }}>
                        <Typography variant="body2" color="text.secondary">
                          No compatibility data available for this device type.
                        </Typography>
                      </Box>
                    )
                  }
                  return visible.map(f => (
                    <Box key={f.key} sx={f.span2 ? { gridColumn: 'span 2' } : undefined}>
                      <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>{f.label}</Typography>
                      <ReadOnlyField>{f.getValue()}</ReadOnlyField>
                    </Box>
                  ))
                })()}
              </Box>
            </DialogContent>
            <DialogActions>
              <Button onClick={() => setEditingDevice(null)}>
                Close
              </Button>
            </DialogActions>
          </>
        ) : editTab === 'products' ? (
          <>
            <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column' }}>
              <Box sx={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0, minWidth: 0, gap: 2 }}>
                {/* Header */}
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 1.5 }}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                    Compatible Products &mdash; {editingDevice?.manufacturer_name || editingDevice?.manufacturer} {editingDevice?.name}
                  </Typography>
                  <StatusChip
                    status={editingDevice?.lifecycle_status || 'unknown'}
                    label={`Device Status: ${editingDevice?.lifecycle_status === 'eol' ? 'EOL' : editingDevice?.lifecycle_status}`}
                  />
                </Box>

                {/* Summary Cards */}
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', md: 'repeat(4, minmax(0, 1fr))' }, gap: 1.5 }}>
                  <Card variant="outlined">
                    <CardContent sx={{ textAlign: 'center', py: 1.5, '&:last-child': { pb: 1.5 } }}>
                      <Typography variant="h5" sx={{ fontWeight: 700 }}>{stats.total}</Typography>
                      <Typography variant="caption" color="text.secondary">Total Compatible</Typography>
                    </CardContent>
                  </Card>
                  <Card variant="outlined">
                    <CardContent sx={{ textAlign: 'center', py: 1.5, '&:last-child': { pb: 1.5 } }}>
                      <Typography variant="h5" sx={{ fontWeight: 700, color: 'success.main' }}>{stats.active}</Typography>
                      <Typography variant="caption" color="text.secondary">Active</Typography>
                    </CardContent>
                  </Card>
                  <Card variant="outlined">
                    <CardContent sx={{ textAlign: 'center', py: 1.5, '&:last-child': { pb: 1.5 } }}>
                      <Typography variant="h5" sx={{ fontWeight: 700, color: 'text.disabled' }}>{stats.inactive}</Typography>
                      <Typography variant="caption" color="text.secondary">Inactive</Typography>
                    </CardContent>
                  </Card>
                  <Card variant="outlined">
                    <CardContent sx={{ textAlign: 'center', py: 1.5, '&:last-child': { pb: 1.5 } }}>
                      <Typography variant="h5" sx={{ fontWeight: 700, color: 'error.main' }}>{stats.eol + stats.outOfStock + stats.other}</Typography>
                      <Typography variant="caption" color="text.secondary">EOL / OOS / Other</Typography>
                    </CardContent>
                  </Card>
                </Box>

                {/* Search and Filters */}
                <Box sx={{ display: 'flex', gap: 1.25, flexWrap: 'wrap' }}>
                  <SearchBar
                    placeholder="Search name, SKU, UPC..."
                    value={compProdSearch}
                    onChange={e => setCompProdSearch(e.target.value)}
                    sx={{ flex: '1 1 200px' }}
                  />
                  <FormControl size="small" sx={{ flex: '1 1 120px' }}>
                    <Select
                      value={compProdVendor}
                      onChange={e => setCompProdVendor(e.target.value)}
                      displayEmpty
                    >
                      <MenuItem value="">All Vendors</MenuItem>
                      {vendors.map(v => (
                        <MenuItem key={v.id} value={v.id}>{v.name}</MenuItem>
                      ))}
                    </Select>
                  </FormControl>
                  <FormControl size="small" sx={{ flex: '1 1 120px' }}>
                    <Select
                      value={compProdCategory}
                      onChange={e => setCompProdCategory(e.target.value)}
                      displayEmpty
                    >
                      <MenuItem value="">All Categories</MenuItem>
                      {compProductCategories.map((c: string) => (
                        <MenuItem key={c} value={c}>{c}</MenuItem>
                      ))}
                    </Select>
                  </FormControl>
                  <FormControl size="small" sx={{ flex: '1 1 120px' }}>
                    <Select
                      value={compProdStatus}
                      onChange={e => setCompProdStatus(e.target.value)}
                      displayEmpty
                    >
                      <MenuItem value="">All Statuses</MenuItem>
                      <MenuItem value="active">Active</MenuItem>
                      <MenuItem value="inactive">Inactive</MenuItem>
                      <MenuItem value="draft">Draft</MenuItem>
                      <MenuItem value="pending_review">Pending Review</MenuItem>
                      <MenuItem value="archived">Archived</MenuItem>
                      <MenuItem value="eol">EOL</MenuItem>
                      <MenuItem value="out_of_stock">Out of Stock</MenuItem>
                    </Select>
                  </FormControl>
                  {(compProdSearch || compProdVendor || compProdCategory || compProdStatus) && (
                    <Button
                      variant="outlined"
                      size="small"
                      onClick={() => {
                        setCompProdSearch('')
                        setCompProdVendor('')
                        setCompProdCategory('')
                        setCompProdStatus('')
                      }}
                    >
                      Clear
                    </Button>
                  )}
                </Box>

                {/* Table */}
                <TableContainer component={Paper} variant="outlined" sx={{ flex: 1, minHeight: 160, minWidth: 0, overflow: 'auto' }}>
                  {isLoadingCompProducts ? (
                    <Box sx={{ p: 3, textAlign: 'center' }}>
                      <Typography variant="body2" color="text.secondary">Loading compatible products...</Typography>
                    </Box>
                  ) : compProducts.length === 0 ? (
                    <Box sx={{ p: 3, textAlign: 'center' }}>
                      <Typography variant="body2" color="text.secondary">
                        No compatible products are currently mapped to this device.
                      </Typography>
                    </Box>
                  ) : filteredCompProducts.length === 0 ? (
                    <Box sx={{ p: 3, textAlign: 'center' }}>
                      <Typography variant="body2" color="text.secondary">
                        No compatible products found matching your filters.
                      </Typography>
                    </Box>
                  ) : (
                    <Table size="small" stickyHeader sx={{ minWidth: 900 }}>
                      <TableHead>
                        <TableRow>
                          <TableCell>Vendor</TableCell>
                          <TableCell>Image</TableCell>
                          <TableCell>Product Name</TableCell>
                          <TableCell>SKU</TableCell>
                          <TableCell>UPC</TableCell>
                          <TableCell>Category</TableCell>
                          <TableCell>Status</TableCell>
                          <TableCell align="center">Action</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {filteredCompProducts.map((p: any) => (
                          <TableRow key={p.id} hover>
                            <TableCell sx={{ fontSize: '0.75rem' }}>{p.vendor_name || '\u2014'}</TableCell>
                            <TableCell>
                              {p.primary_image_url ? (
                                <Box
                                  component="img"
                                  src={p.primary_image_url}
                                  alt={p.name}
                                  sx={{
                                    width: 28,
                                    height: 28,
                                    objectFit: 'contain',
                                    borderRadius: 0.5,
                                    bgcolor: '#fff',
                                    border: 1,
                                    borderColor: 'divider',
                                  }}
                                />
                              ) : (
                                <Box
                                  sx={{
                                    width: 28,
                                    height: 28,
                                    borderRadius: 0.5,
                                    bgcolor: 'action.hover',
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'center',
                                    border: 1,
                                    borderColor: 'divider',
                                  }}
                                >
                                  <SmartphoneIcon sx={{ fontSize: 14, color: 'text.disabled' }} />
                                </Box>
                              )}
                            </TableCell>
                            <TableCell sx={{ fontSize: '0.75rem', fontWeight: 500 }}>{p.name}</TableCell>
                            <TableCell sx={{ fontFamily: MONO_FONT, fontSize: '0.6875rem' }}>{p.sku}</TableCell>
                            <TableCell sx={{ fontFamily: MONO_FONT, fontSize: '0.6875rem' }}>{p.upc || '\u2014'}</TableCell>
                            <TableCell sx={{ fontSize: '0.6875rem' }}>{p.product_category || '\u2014'}</TableCell>
                            <TableCell>
                              <StatusChip status={p.status || 'unknown'} />
                            </TableCell>
                            <TableCell align="center">
                              <Button
                                size="small"
                                sx={{ fontSize: '0.6875rem', py: 0.25, px: 1, minHeight: 0 }}
                                onClick={() => handleViewProduct(p)}
                              >
                                View Product
                              </Button>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                </TableContainer>
              </Box>
            </DialogContent>
            <DialogActions>
              <Button onClick={() => setEditingDevice(null)}>
                Close
              </Button>
            </DialogActions>
          </>
        ) : (
          <>
            <DialogContent dividers>
              <Box sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                {!auditHistory || auditHistory.length === 0 ? (
                  <Box sx={{ p: 3, textAlign: 'center' }}>
                    <Typography variant="body2" color="text.secondary">
                      No audit history records found for this device.
                    </Typography>
                  </Box>
                ) : (
                  <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                    {auditHistory.map((record: any) => (
                      <Paper
                        key={record.id}
                        variant="outlined"
                        sx={{ p: 1.5 }}
                      >
                        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, justifyContent: 'space-between', mb: 0.75 }}>
                          <Chip
                            label={record.event_code}
                            color="info"
                            size="small"
                            variant="filled"
                            sx={{ fontSize: '0.6875rem', textTransform: 'none' }}
                          />
                          <Typography variant="caption" color="text.secondary">
                            {formatDate(record.created_at)}
                          </Typography>
                        </Box>
                        <Typography variant="body2" sx={{ fontWeight: 500 }}>
                          {record.description}
                        </Typography>
                        {record.actor_id && (
                          <Typography variant="caption" color="text.secondary" sx={{ mt: 0.5, display: 'block' }}>
                            Actor ID: {record.actor_id}
                          </Typography>
                        )}
                      </Paper>
                    ))}
                  </Box>
                )}
              </Box>
            </DialogContent>
            <DialogActions>
              <Button onClick={() => setEditingDevice(null)}>
                Close
              </Button>
            </DialogActions>
          </>
        )}
      </Dialog>

      {/* Product Detail Preview Dialog */}
      <Dialog
        open={!!previewProduct}
        onClose={() => { setPreviewProduct(null); setPreviewProductDetail(null) }}
        maxWidth="md"
        fullWidth
        slotProps={{ paper: { sx: { maxHeight: '85dvh' } } }}
      >
        <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          Product Detail
          <IconButton size="small" onClick={() => { setPreviewProduct(null); setPreviewProductDetail(null) }}>
            <CloseIcon />
          </IconButton>
        </DialogTitle>
        <DialogContent dividers>
          {isLoadingPreview ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
              <CircularProgress size={32} />
            </Box>
          ) : previewProductDetail ? (
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <Box sx={{ display: 'flex', gap: 2.5, flexWrap: 'wrap' }}>
                {previewProductDetail.primary_image_url && (
                  <Box
                    component="img"
                    src={previewProductDetail.primary_image_url}
                    alt={previewProductDetail.name}
                    sx={{ width: 120, height: 120, objectFit: 'contain', borderRadius: 1, border: 1, borderColor: 'divider', bgcolor: '#fff', flexShrink: 0 }}
                  />
                )}
                <Box sx={{ flex: 1, minWidth: 200 }}>
                  <Typography variant="h6" sx={{ fontWeight: 600, mb: 0.5 }}>{previewProductDetail.name}</Typography>
                  <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
                    <StatusChip status={previewProductDetail.status || 'unknown'} />
                    {previewProductDetail.selling_status && (
                      <Chip size="small" label={previewProductDetail.selling_status.replace(/_/g, ' ')} variant="outlined" />
                    )}
                  </Box>
                  {previewProductDetail.description && (
                    <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{previewProductDetail.description}</Typography>
                  )}
                </Box>
              </Box>

              <Divider />

              <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 1.5 }}>
                {[
                  { label: 'SKU', value: previewProductDetail.sku },
                  { label: 'UPC', value: previewProductDetail.upc },
                  { label: 'Brand', value: previewProductDetail.brand },
                  { label: 'Category', value: previewProductDetail.product_category },
                  { label: 'Vendor', value: previewProductDetail.vendor_name },
                  { label: 'Color', value: previewProductDetail.system_color || previewProductDetail.color },
                  // Prices are stored with four decimals and dates as YYYY-MM-DD: show them like the rest of the app.
                  { label: 'MSRP', value: previewProductDetail.msrp ? formatCurrency(previewProductDetail.msrp) : null },
                  { label: 'Wholesale', value: previewProductDetail.wholesale_price ? formatCurrency(previewProductDetail.wholesale_price) : null },
                  { label: 'MAP Price', value: previewProductDetail.map_price ? formatCurrency(previewProductDetail.map_price) : null },
                  { label: 'Compatibility', value: previewProductDetail.compatibility_status },
                  { label: 'Launch Date', value: previewProductDetail.launch_date ? formatDate(previewProductDetail.launch_date) : null },
                  { label: 'Release Date', value: previewProductDetail.release_date ? formatDate(previewProductDetail.release_date) : null },
                ].filter(f => f.value).map(f => (
                  <Box key={f.label}>
                    <Typography variant="caption" color="text.secondary">{f.label}</Typography>
                    <Typography variant="body2" sx={{ fontWeight: 500 }}>{f.value}</Typography>
                  </Box>
                ))}
              </Box>

              {previewProductDetail.compatible_devices && previewProductDetail.compatible_devices.length > 0 && (
                <>
                  <Divider />
                  <Box>
                    <Typography variant="subtitle2" sx={{ mb: 1 }}>Compatible Devices</Typography>
                    <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                      {previewProductDetail.compatible_devices.map((d: any, i: number) => (
                        <Chip key={i} label={d.device_name || d.name || d} size="small" variant="outlined" />
                      ))}
                    </Box>
                  </Box>
                </>
              )}
            </Box>
          ) : (
            <Box sx={{ p: 3, textAlign: 'center' }}>
              <Typography variant="body2" color="text.secondary">Product details not available.</Typography>
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => { setPreviewProduct(null); setPreviewProductDetail(null) }}>
            Close
          </Button>
        </DialogActions>
      </Dialog>

      {/* Shared ConfirmDialog for delete actions */}
      <ConfirmDialog {...dialogProps} />
    </Box>
  )
}
