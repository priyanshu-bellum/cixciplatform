import React, { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import IconButton from '@mui/material/IconButton'
import TextField from '@mui/material/TextField'
import Table from '@mui/material/Table'
import TableBody from '@mui/material/TableBody'
import TableCell from '@mui/material/TableCell'
import TableContainer from '@mui/material/TableContainer'
import TableHead from '@mui/material/TableHead'
import TableRow from '@mui/material/TableRow'
import Paper from '@mui/material/Paper'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Drawer from '@mui/material/Drawer'
import Skeleton from '@mui/material/Skeleton'
import Alert from '@mui/material/Alert'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Chip from '@mui/material/Chip'

import AddIcon from '@mui/icons-material/Add'
import CloseIcon from '@mui/icons-material/Close'
import CalendarTodayIcon from '@mui/icons-material/CalendarToday'
import PersonIcon from '@mui/icons-material/Person'
import ShoppingBagIcon from '@mui/icons-material/ShoppingBag'
import LocalShippingIcon from '@mui/icons-material/LocalShipping'
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutlined'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutlined'
import TagIcon from '@mui/icons-material/Tag'
import EmailIcon from '@mui/icons-material/Email'
import PlaceIcon from '@mui/icons-material/Place'
import EditIcon from '@mui/icons-material/Edit'
import InventoryIcon from '@mui/icons-material/Inventory'

import api from '../lib/apiClient'
import Pagination, { usePagination } from '../components/Pagination'
import PageHeader from '../components/layout/PageHeader'
import StatusChip from '../components/data-display/StatusChip'
import ConfirmDialog from '../components/feedback/ConfirmDialog'
import { useSnackbar } from '../components/feedback/SnackbarProvider'
import { useConfirmDialog } from '../hooks/useConfirmDialog'
import { formatCurrency, formatDate, getImageUrl } from '../lib/formatters'
import { useAuthStore } from '../stores/authStore'
import { errorText } from '../lib/apiErrors'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import OrderFilterBar from './orders/OrderFilterBar'
import { EMPTY_ORDER_FILTERS, hasOrderFilters, orderFilterParams, type OrderFilterOptions } from './orders/orderFilters'

// Vendor answer to an accepted order, as returned in vendor_submissions (TASK-047).
type VendorSubmission = {
  suborder_id: string
  vendor_name: string
  po_number: string
  state: 'sending' | 'sent' | 'waiting' | 'cancelled' | 'action_needed' | 'issue'
  test_mode: boolean
  message: string
  can_correct_shipping: boolean
}

// One vendor's shipment of an order, as returned in suborder_shipments.
type VendorShipment = {
  suborder_id: string
  vendor_company_reference?: string
  vendor_name?: string
  shipping_carrier?: string | null
  tracking_number?: string | null
  vendor_order_number?: string | null
  shipped_date?: string | null
  delivered_date?: string | null
}

const SUBMISSION_LABELS: Record<VendorSubmission['state'], string> = {
  sending: 'Sending to vendor', sent: 'Sent to vendor', waiting: 'Waiting for confirmation',
  cancelled: 'Cancelled', action_needed: 'Vendor refused: action needed', issue: 'Not sent yet',
}
const submissionSeverity = (state: VendorSubmission['state']) =>
  state === 'action_needed' ? 'warning' : state === 'issue' ? 'error' : state === 'sent' ? 'success' : 'info'

const DEFAULT_FORM_DATA = {
  buyer_order_number: '',
  buyer_id: '',
  vendor_id: '',
  order_date_time: new Date().toISOString().slice(0, 19),
  first_name: '',
  last_name: '',
  email: '',
  address1: '',
  address2: '',
  city: '',
  state: '',
  zip_code: '',
  sku: '',
  product_name: '',
  vendor_color: '',
  quantity: 1,
  upc: '',
}

export default function OrdersPage() {
  const navigate = useNavigate()
  const { showSnackbar } = useSnackbar()
  const { dialogProps, confirm } = useConfirmDialog()
  const { user } = useAuthStore()
  const isVendor = user?.company_type === 'vendor'
  const isBuyer = user?.company_type === 'buyer'

  const [searchParams, setSearchParams] = useSearchParams()
  const [pickedOrderId, setPickedOrderId] = useState<string | null>(null)
  // Notification links open an order with /orders?order=<id>; picking or closing an order clears it.
  const selectedOrderId = searchParams.get('order') || pickedOrderId
  const setSelectedOrderId = (id: string | null) => {
    setPickedOrderId(id)
    if (searchParams.has('order')) {
      const next = new URLSearchParams(searchParams)
      next.delete('order')
      setSearchParams(next, { replace: true })
    }
  }
  const [showNewOrderModal, setShowNewOrderModal] = useState(false)
  const [inputMode, setInputMode] = useState<'form' | 'json'>('form')
  const [formData, setFormData] = useState(DEFAULT_FORM_DATA)
  const [rawJson, setRawJson] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formSuccess, setFormSuccess] = useState<string | null>(null)

  // Shipping Modal State
  const [showShippingModal, setShowShippingModal] = useState(false)
  const [shippingError, setShippingError] = useState<string | null>(null)
  const [shippingSuccess, setShippingSuccess] = useState<string | null>(null)
  const [isUpdatingShipping, setIsUpdatingShipping] = useState(false)
  const [pendingExportSubId, setPendingExportSubId] = useState<string | null>(null)
  const [correctionMode, setCorrectionMode] = useState(false)
  const [shippingForm, setShippingForm] = useState({
    customer_first_name: '',
    customer_last_name: '',
    email: '',
    address_1: '',
    address_2: '',
    city: '',
    state: '',
    zip: '',
    country: 'US',
  })

  // Order list search and filters, applied by the server within the caller's scope (TASK-050)
  const [filters, setFilters] = useState(EMPTY_ORDER_FILTERS)
  const debouncedSearch = useDebouncedValue(filters.search, 350)
  const listParams = orderFilterParams({ ...filters, search: debouncedSearch })
  const filtered = hasOrderFilters(filters)
  const { data: filterOptions } = useQuery<OrderFilterOptions>({
    queryKey: ['order-filter-options'],
    queryFn: () => api.get('/routing/orders/filter-options/').then(r => r.data),
    staleTime: 5 * 60 * 1000,
  })

  // Fetch orders list
  const { data, isLoading: isFirstLoad, isPlaceholderData, isError: isListError, error: listError, refetch: refetchOrders } = useQuery({
    queryKey: ['orders', listParams],
    queryFn: () => api.get('/routing/orders/', { params: { paginate: 'false', ...listParams } }).then(r => r.data),
    placeholderData: keepPreviousData,
  })
  const orders = data?.results ?? (Array.isArray(data) ? data : [])
  // Skeleton rows on the first load and while a new search / filter loads.
  const isLoading = isFirstLoad || isPlaceholderData

  const {
    currentPage,
    setCurrentPage,
    totalPages,
    totalItems,
    paginatedItems: paginatedOrders,
  } = usePagination(orders, 50)

  // Fetch detail for selected order
  const { data: orderDetail, refetch: refetchOrderDetail } = useQuery({
    queryKey: ['order-detail', selectedOrderId],
    queryFn: () => api.get(`/routing/orders/${selectedOrderId}/`).then(r => r.data),
    enabled: !!selectedOrderId,
  })

  // Buyers never see vendor names (TASK-052): each vendor's part of an order is "Shipment N".
  const hideVendor = !isVendor && !user?.is_cixci_admin
  const shipmentNo: Record<string, number> = {}
  ;((orderDetail?.suborder_shipments || []) as VendorShipment[]).forEach((s, i) => {
    shipmentNo[s.suborder_id] = i + 1
    if (s.vendor_company_reference) shipmentNo[s.vendor_company_reference] = i + 1
  })
  const partyLabel = (key: string | undefined, name?: string) => {
    if (!hideVendor) return name || 'Vendor'
    const n = key ? shipmentNo[key] : undefined
    return n ? `Shipment ${n}` : 'Shipment'
  }

  // Fetch lines/items for selected order
  // A line totals at the viewer's own wholesale price x quantity (the order's price
  // snapshot), never MSRP x quantity.
  type PricedLine = {
    quantity: number; line_total?: number | string | null; msrp_snapshot?: number | string | null
    vendor_wholesale_price?: number | null; buyer_wholesale_price?: number | null; unit_price_snapshot?: number | null
  }
  const orderLineTotal = (line: PricedLine): number => {
    const unit = isVendor ? line.vendor_wholesale_price : (line.buyer_wholesale_price ?? line.unit_price_snapshot)
    return unit != null ? Number(unit) * line.quantity : Number(line.line_total) || 0
  }

  const { data: orderLines, isLoading: isLoadingLines } = useQuery({
    queryKey: ['order-lines', selectedOrderId],
    queryFn: () => api.get(`/routing/orders/${selectedOrderId}/lines/`).then(r => r.data),
    enabled: !!selectedOrderId,
  })

  // Fetch suborders for selected order
  const { data: suborders, isLoading: isLoadingSubs, refetch: refetchSuborders } = useQuery({
    queryKey: ['order-suborders', selectedOrderId],
    queryFn: () => api.get(`/routing/orders/${selectedOrderId}/suborders/`).then(r => r.data),
    enabled: !!selectedOrderId,
  })

  const handleOpenCreateModal = () => {
    setFormData({
      ...DEFAULT_FORM_DATA,
      buyer_order_number: `ORD-${Date.now().toString().slice(-6)}`,
      order_date_time: new Date().toISOString().slice(0, 19),
    })
    setRawJson('')
    setFormError(null)
    setFormSuccess(null)
    setShowNewOrderModal(true)
  }

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault()
    setFormError(null)
    setFormSuccess(null)
    setIsSubmitting(true)

    try {
      let payload: any = {}
      if (inputMode === 'json') {
        try {
          payload = JSON.parse(rawJson)
        } catch (err: any) {
          throw new Error('Invalid JSON payload: ' + err.message)
        }
      } else {
        payload = {
          ...formData,
          quantity: Number(formData.quantity) || 1,
        }
        if (!payload.buyer_id) delete payload.buyer_id
        if (!payload.vendor_id) delete payload.vendor_id
      }

      // Client-side completeness guard
      const fn = (payload.first_name || '').trim()
      const ln = (payload.last_name || '').trim()
      const a1 = (payload.address1 || payload.address_1 || '').trim()
      const ci = (payload.city || '').trim()
      const st = (payload.state || '').trim()
      const zp = (payload.zip_code || payload.zip || '').trim()
      const bon = (payload.buyer_order_number || '').trim()
      const sku = (payload.sku || '').trim()
      const upc = (payload.upc || '').trim()

      if (!bon) throw new Error('Buyer Order Number is required.')
      if (!fn) throw new Error('Customer First Name is required.')
      if (!ln) throw new Error('Customer Last Name is required.')
      if (!a1) throw new Error('Customer Shipping Address (Address Line 1) is required.')
      if (!ci) throw new Error('Customer City is required.')
      if (!st) throw new Error('Customer State is required.')
      if (!zp) throw new Error('Customer Zip Code is required.')
      if (!payload.order_lines && !sku && !upc) throw new Error('Order must include a valid Product SKU or UPC.')

      const res = await api.post('/routing/orders/', payload)
      setFormSuccess('Order created successfully!')
      refetchOrders()
      setTimeout(() => {
        setShowNewOrderModal(false)
        setFormSuccess(null)
        if (res.data?.id) {
          setSelectedOrderId(res.data.id)
        }
      }, 700)
    } catch (err: any) {
      const respData = err.response?.data
      let msg = err.message || 'Failed to create order.'
      if (respData) {
        const detail = respData.detail ?? respData
        if (typeof detail === 'string') {
          msg = detail
        } else if (Array.isArray(detail)) {
          msg = detail.join(' ')
        } else if (typeof detail === 'object') {
          const msgs: string[] = []
          for (const [k, v] of Object.entries(detail)) {
            msgs.push(`${k}: ${Array.isArray(v) ? v.join(', ') : v}`)
          }
          msg = msgs.join('; ')
        }
      }
      setFormError(msg)
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleOpenShippingModal = (errorContext?: string, autoRetrySubId?: string, correction = false) => {
    const cust = orderDetail?.customer_details || {}
    const subCust = suborders?.[0]?.routing_snapshot?.customer_shipping || {}

    setShippingForm({
      customer_first_name: orderDetail?.first_name || cust.first_name || subCust.customer_first_name || subCust.first_name || '',
      customer_last_name: orderDetail?.last_name || cust.last_name || subCust.customer_last_name || subCust.last_name || '',
      email: orderDetail?.email || cust.email || subCust.email || subCust.customer_email || '',
      address_1: orderDetail?.address1 || cust.address1 || subCust.address_1 || subCust.address1 || '',
      address_2: orderDetail?.address2 || cust.address2 || subCust.address_2 || subCust.address2 || '',
      city: orderDetail?.city || cust.city || subCust.city || '',
      state: orderDetail?.state || cust.state || subCust.state || '',
      zip: orderDetail?.zip_code || cust.zip_code || subCust.zip || subCust.zip_code || '',
      country: subCust.country || 'US',
    })
    setShippingError(errorContext || null)
    setShippingSuccess(null)
    setPendingExportSubId(autoRetrySubId || null)
    setCorrectionMode(correction)
    setShowShippingModal(true)
  }

  const handleSaveShipping = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedOrderId) return

    setIsUpdatingShipping(true)
    setShippingError(null)
    setShippingSuccess(null)

    if (correctionMode) {
      try {
        const response = await api.post(`/routing/orders/${selectedOrderId}/correct-shipping/`, {
          first_name: shippingForm.customer_first_name,
          last_name: shippingForm.customer_last_name,
          email: shippingForm.email,
          address1: shippingForm.address_1,
          address2: shippingForm.address_2,
          city: shippingForm.city,
          state: shippingForm.state,
          zip_code: shippingForm.zip,
          country: shippingForm.country,
        })
        await Promise.all([refetchOrders(), refetchOrderDetail(), refetchSuborders()])
        setShowShippingModal(false)
        showSnackbar(response.data?.detail || 'Shipping corrected and sent to the vendor again.', 'success')
      } catch (err: unknown) {
        setShippingError(errorText(err, 'Failed to correct the shipping address.'))
      } finally {
        setIsUpdatingShipping(false)
      }
      return
    }

    try {
      await api.patch(`/routing/orders/${selectedOrderId}/update-shipping/`, {
        customer_first_name: shippingForm.customer_first_name,
        customer_last_name: shippingForm.customer_last_name,
        email: shippingForm.email,
        address_1: shippingForm.address_1,
        address_2: shippingForm.address_2,
        city: shippingForm.city,
        state: shippingForm.state,
        zip: shippingForm.zip,
        country: shippingForm.country,
      })

      await Promise.all([
        refetchOrders(),
        refetchOrderDetail(),
        refetchSuborders(),
      ])

      if (pendingExportSubId) {
        setShippingSuccess('Shipping updated! Retrying manual export...')
        try {
          await api.post('/routing/orders/manual-export/', {
            suborder_ids: [pendingExportSubId],
            confirm: true,
          })
          setShowShippingModal(false)
          setPendingExportSubId(null)
          showSnackbar('Shipping updated and manual export initiated successfully! Redirecting to Fulfillment Export Logs...', 'success')
          navigate('/fulfillment?tab=exportLogs', { state: { tab: 'exportLogs' } })
          return
        } catch (exportErr: any) {
          const exportErrDetail = errorText(exportErr, 'Failed to auto-retry export after updating shipping.')
          setShippingError(exportErrDetail)
          setIsUpdatingShipping(false)
          return
        }
      }

      setShippingSuccess('Shipping details updated successfully!')
      setTimeout(() => {
        setShowShippingModal(false)
      }, 800)
    } catch (err: any) {
      setShippingError(errorText(err, 'Failed to update shipping information.'))
    } finally {
      setIsUpdatingShipping(false)
    }
  }

  const handleManualExport = async (subId: string) => {
    const confirmed = await confirm({
      title: 'Manual Export',
      message: 'Manually export this suborder to the vendor?',
      confirmLabel: 'Export',
      confirmColor: 'primary',
    })
    if (!confirmed) return

    try {
      await api.post('/routing/orders/manual-export/', { suborder_ids: [subId], confirm: true })
      showSnackbar('Manual export initiated successfully! Redirecting to Export Logs...', 'success')
      refetchOrders()
      refetchOrderDetail()
      refetchSuborders()
      navigate('/fulfillment?tab=exportLogs', { state: { tab: 'exportLogs' } })
    } catch (err: any) {
      const errorDetail = errorText(err, '')
      const ineligibleSuborders = err.response?.data?.preview?.ineligible_suborders || []
      const errorList = ineligibleSuborders.flatMap((item: any) => item.errors || [])

      const isShippingIssue = errorDetail.toLowerCase().includes('ineligible') ||
        errorList.some((msg: string) => /shipping|address|zip|city|state|customer/i.test(msg))

      if (isShippingIssue) {
        const reason = errorList.length > 0
          ? errorList.join('; ')
          : errorDetail || 'Missing required customer shipping information.'
        handleOpenShippingModal(
          `Export failed: ${reason}. Please supply the customer shipping details below to proceed.`,
          subId
        )
      } else {
        showSnackbar(errorDetail || 'Failed to trigger manual export.', 'error')
      }
    }
  }

  /* ---------- Shared sx helpers ---------- */
  const sectionTitleSx = {
    fontSize: 11,
    fontWeight: 600,
    color: 'text.secondary',
    textTransform: 'uppercase',
    letterSpacing: '0.8px',
    mb: 1.5,
    display: 'flex',
    alignItems: 'center',
    gap: 1,
  } as const

  const detailCardSx = {
    bgcolor: 'action.hover',
    border: 1,
    borderColor: 'divider',
    borderRadius: 1,
    p: 2,
    display: 'grid',
    gridTemplateColumns: 'repeat(2, 1fr)',
    gap: 2,
  } as const

  const detailLabelSx = {
    fontSize: 11,
    color: 'text.secondary',
    fontWeight: 500,
  } as const

  const detailValueSx = {
    fontSize: 13,
    color: 'text.secondary',
  } as const

  const monoSx = {
    fontFamily: '"JetBrains Mono", monospace',
  } as const

  const formLabelSx = {
    fontSize: 11,
    fontWeight: 600,
    color: 'text.secondary',
    mb: 0.5,
  } as const

  return (
    <Box>
      <PageHeader
        title="Orders"
        subtitle="Buyer orders and vendor routing specification"
        actions={
          !isBuyer ? (
            <Button
              variant="contained"
              startIcon={<AddIcon />}
              onClick={handleOpenCreateModal}
              size="small"
            >
              New Order
            </Button>
          ) : undefined
        }
      />

      <OrderFilterBar
        filters={filters}
        onChange={next => { setFilters(next); setCurrentPage(1) }}
        options={filterOptions}
        isVendor={isVendor}
        total={orders.length}
      />
      {isListError && (
        <Alert severity="error" sx={{ mb: 1.5 }}>{errorText(listError, 'Could not load orders.')}</Alert>
      )}

      {/* ---- Orders Table ---- */}
      <Paper variant="outlined" sx={{ overflow: 'hidden' }}>
        {isLoading ? (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Order ID</TableCell>
                  <TableCell>Buyer Order #</TableCell>
                  <TableCell>Buyer</TableCell>
                  <TableCell>Placed</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Customer Name</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {Array.from({ length: 8 }).map((_, i) => (
                  <TableRow key={i}>
                    <TableCell><Skeleton width="70%" /></TableCell>
                    <TableCell><Skeleton width="60%" /></TableCell>
                    <TableCell><Skeleton width="50%" /></TableCell>
                    <TableCell><Skeleton width="55%" /></TableCell>
                    <TableCell><Skeleton variant="rounded" width={64} height={24} /></TableCell>
                    <TableCell><Skeleton width="65%" /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        ) : orders.length === 0 ? (
          <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', py: 8, color: 'text.disabled', gap: 1 }}>
            <InventoryIcon sx={{ fontSize: 40 }} />
            <Typography variant="body2">{filtered ? 'No orders match these filters' : 'No orders yet'}</Typography>
            {filtered && (
              <Button size="small" onClick={() => { setFilters(EMPTY_ORDER_FILTERS); setCurrentPage(1) }}>Clear filters</Button>
            )}
          </Box>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Order ID</TableCell>
                  <TableCell>Buyer Order #</TableCell>
                  <TableCell>Buyer</TableCell>
                  <TableCell>Placed</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Customer Name</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {paginatedOrders.map((o: any) => (
                  <TableRow
                    key={o.id}
                    hover
                    onClick={() => setSelectedOrderId(o.id)}
                    sx={{ cursor: 'pointer' }}
                  >
                    <TableCell sx={{ color: 'primary.main', fontWeight: 600, ...monoSx }}>
                      {o.order_id || `${o.id.slice(0, 8)}...`}
                    </TableCell>
                    <TableCell sx={{ fontSize: 12, fontWeight: 550, color: 'text.primary', ...monoSx }}>
                      {o.buyer_order_number || o.buyer_reference || '\u2014'}
                    </TableCell>
                    <TableCell>{o.buyer_name ?? '\u2014'}</TableCell>
                    <TableCell>
                      {formatDate(o.order_date_time || o.placed_at)}
                    </TableCell>
                    <TableCell>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                        <StatusChip status={o.status} />
                        {(() => {
                          // Some, not all, vendors of a multi-vendor order have shipped (TASK-051).
                          const p = o.shipment_progress
                          if (!p || p.vendor_count < 2) return null
                          const partDelivered = p.delivered_vendor_count > 0 && p.delivered_vendor_count < p.vendor_count
                          const partShipped = p.shipped_vendor_count > 0 && p.shipped_vendor_count < p.vendor_count
                          if (!partDelivered && !partShipped) return null
                          const label = partDelivered
                            ? `${p.delivered_vendor_count} of ${p.vendor_count} shipments delivered`
                            : `${p.shipped_vendor_count} of ${p.vendor_count} shipments sent`
                          return <Chip size="small" variant="outlined" color="info" label={label} sx={{ fontSize: 11, height: 22 }} />
                        })()}
                        {o.needs_attention && (() => {
                          const refused = (o.vendor_submissions || []).some((v: VendorSubmission) => v.state === 'action_needed')
                          return <Chip size="small" variant="outlined" color={refused ? 'warning' : 'error'}
                            label={refused ? 'Vendor refused' : 'Vendor issue'} sx={{ fontSize: 11, height: 22 }} />
                        })()}
                      </Box>
                    </TableCell>
                    <TableCell>
                      {o.customer_name ?? (o.first_name ? `${o.first_name} ${o.last_name || ''}`.trim() : '\u2014')}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      <Pagination
        currentPage={currentPage}
        totalPages={totalPages}
        totalItems={totalItems}
        pageSize={50}
        onPageChange={setCurrentPage}
        itemName="orders"
      />

      {/* ---- CREATE / INGEST BUYER ORDER MODAL ---- */}
      <Dialog
        open={showNewOrderModal}
        onClose={() => setShowNewOrderModal(false)}
        maxWidth="sm"
        fullWidth
        slotProps={{ paper: { sx: { maxHeight: '90vh' } } }}
      >
        <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', pb: 1 }}>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>
              New Buyer Order
            </Typography>
            <Typography variant="caption" color="text.secondary">
              Ingest an order matching the 17-field Order Data Specification for Buyers
            </Typography>
          </Box>
          <IconButton size="small" onClick={() => setShowNewOrderModal(false)}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </DialogTitle>

        <DialogContent dividers sx={{ p: 3 }}>
          {/* Mode Toggle */}
          <ToggleButtonGroup
            value={inputMode}
            exclusive
            onChange={(_e, val) => {
              if (val) {
                if (val === 'json' && !rawJson) {
                  setRawJson(JSON.stringify(formData, null, 2))
                }
                setInputMode(val)
              }
            }}
            size="small"
            sx={{ mb: 2 }}
          >
            <ToggleButton value="form">Form View</ToggleButton>
            <ToggleButton value="json">Raw JSON</ToggleButton>
          </ToggleButtonGroup>

          {formError && (
            <Alert severity="error" icon={<ErrorOutlineIcon fontSize="small" />} sx={{ mb: 2 }}>
              {formError}
            </Alert>
          )}

          {formSuccess && (
            <Alert severity="success" icon={<CheckCircleOutlineIcon fontSize="small" />} sx={{ mb: 2 }}>
              {formSuccess}
            </Alert>
          )}

          <Box component="form" id="create-order-form" onSubmit={handleCreateOrder}>
            {inputMode === 'json' ? (
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600 }}>
                  Order Data JSON Payload (17 Fields)
                </Typography>
                <TextField
                  multiline
                  rows={16}
                  value={rawJson}
                  onChange={(e) => setRawJson(e.target.value)}
                  placeholder="Paste order JSON with vendor_id, first_name, last_name, email, address1, etc."
                  fullWidth
                  slotProps={{
                    input: { sx: { ...monoSx, fontSize: 12, lineHeight: 1.4 } },
                  }}
                />
              </Box>
            ) : (
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2.5 }}>
                {/* Section 1: Order Identifiers */}
                <Box>
                  <Typography sx={{ ...formLabelSx, textTransform: 'uppercase', mb: 1.25, display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, fontWeight: 700 }}>
                    <TagIcon sx={{ fontSize: 14, color: 'primary.main' }} /> 1. Order Identifiers
                  </Typography>
                  <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 1.5 }}>
                    <Box>
                      <Typography sx={formLabelSx}>Buyer Order Number *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.buyer_order_number}
                        onChange={e => setFormData({ ...formData, buyer_order_number: e.target.value })}
                        placeholder="e.g. ORD-100234"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Buyer ID (Optional UUID)</Typography>
                      <TextField
                        size="small"
                        fullWidth
                        value={formData.buyer_id}
                        onChange={e => setFormData({ ...formData, buyer_id: e.target.value })}
                        placeholder="Auto-resolved if omitted"
                        slotProps={{ input: { sx: monoSx } }}
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Order Date Time (UTC)</Typography>
                      <TextField
                        size="small"
                        type="datetime-local"
                        fullWidth
                        value={formData.order_date_time}
                        onChange={e => setFormData({ ...formData, order_date_time: e.target.value })}
                      />
                    </Box>
                  </Box>
                </Box>

                {/* Section 2: Shipping & Customer Information */}
                <Box>
                  <Typography sx={{ ...formLabelSx, textTransform: 'uppercase', mb: 1.25, display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, fontWeight: 700 }}>
                    <PlaceIcon sx={{ fontSize: 14, color: 'primary.main' }} /> 2. Customer Shipping Information
                  </Typography>
                  <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 1.5 }}>
                    <Box>
                      <Typography sx={formLabelSx}>First Name *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.first_name}
                        onChange={e => setFormData({ ...formData, first_name: e.target.value })}
                        placeholder="e.g. Jane"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Last Name *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.last_name}
                        onChange={e => setFormData({ ...formData, last_name: e.target.value })}
                        placeholder="e.g. Doe"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Email *</Typography>
                      <TextField
                        size="small"
                        type="email"
                        required
                        fullWidth
                        value={formData.email}
                        onChange={e => setFormData({ ...formData, email: e.target.value })}
                        placeholder="e.g. jane.doe@example.com"
                      />
                    </Box>
                    <Box sx={{ gridColumn: '1 / -1' }}>
                      <Typography sx={formLabelSx}>Address 1 *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.address1}
                        onChange={e => setFormData({ ...formData, address1: e.target.value })}
                        placeholder="e.g. 100 Main St"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Address 2</Typography>
                      <TextField
                        size="small"
                        fullWidth
                        value={formData.address2}
                        onChange={e => setFormData({ ...formData, address2: e.target.value })}
                        placeholder="e.g. Suite 400"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>City *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.city}
                        onChange={e => setFormData({ ...formData, city: e.target.value })}
                        placeholder="e.g. Austin"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>State *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.state}
                        onChange={e => setFormData({ ...formData, state: e.target.value })}
                        placeholder="e.g. TX"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Zip Code *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.zip_code}
                        onChange={e => setFormData({ ...formData, zip_code: e.target.value })}
                        placeholder="e.g. 78701"
                      />
                    </Box>
                  </Box>
                </Box>

                {/* Section 3: Product Item & Vendor Details */}
                <Box>
                  <Typography sx={{ ...formLabelSx, textTransform: 'uppercase', mb: 1.25, display: 'flex', alignItems: 'center', gap: 0.75, fontSize: 12, fontWeight: 700 }}>
                    <ShoppingBagIcon sx={{ fontSize: 14, color: 'primary.main' }} /> 3. Product & Vendor Details
                  </Typography>
                  <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 1.5 }}>
                    <Box>
                      <Typography sx={formLabelSx}>Vendor ID (Optional UUID)</Typography>
                      <TextField
                        size="small"
                        fullWidth
                        value={formData.vendor_id}
                        onChange={e => setFormData({ ...formData, vendor_id: e.target.value })}
                        placeholder="Vendor brand UUID"
                        slotProps={{ input: { sx: monoSx } }}
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Product Name *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.product_name}
                        onChange={e => setFormData({ ...formData, product_name: e.target.value })}
                        placeholder="e.g. Ultra Grip Phone Case"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>SKU *</Typography>
                      <TextField
                        size="small"
                        required
                        fullWidth
                        value={formData.sku}
                        onChange={e => setFormData({ ...formData, sku: e.target.value })}
                        placeholder="e.g. SKU-1001"
                        slotProps={{ input: { sx: monoSx } }}
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Vendor Color</Typography>
                      <TextField
                        size="small"
                        fullWidth
                        value={formData.vendor_color}
                        onChange={e => setFormData({ ...formData, vendor_color: e.target.value })}
                        placeholder="e.g. Midnight Black"
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>Quantity *</Typography>
                      <TextField
                        size="small"
                        type="number"
                        required
                        fullWidth
                        slotProps={{ htmlInput: { min: 1 } }}
                        value={formData.quantity}
                        onChange={e => setFormData({ ...formData, quantity: parseInt(e.target.value) || 1 })}
                      />
                    </Box>
                    <Box>
                      <Typography sx={formLabelSx}>UPC</Typography>
                      <TextField
                        size="small"
                        fullWidth
                        value={formData.upc}
                        onChange={e => setFormData({ ...formData, upc: e.target.value })}
                        placeholder="e.g. 012345678905"
                        slotProps={{ input: { sx: monoSx } }}
                      />
                    </Box>
                  </Box>
                </Box>
              </Box>
            )}
          </Box>
        </DialogContent>

        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button
            onClick={() => setShowNewOrderModal(false)}
            disabled={isSubmitting}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            form="create-order-form"
            variant="contained"
            disabled={isSubmitting}
          >
            {isSubmitting ? 'Creating Order...' : 'Submit Buyer Order'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ---- ADD / UPDATE SHIPPING MODAL ---- */}
      <Dialog
        open={showShippingModal}
        onClose={() => setShowShippingModal(false)}
        maxWidth="sm"
        fullWidth
        slotProps={{ paper: { sx: { maxHeight: '90vh' } } }}
      >
        <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', pb: 1 }}>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700, display: 'flex', alignItems: 'center', gap: 1 }}>
              <LocalShippingIcon sx={{ fontSize: 20, color: 'primary.main' }} />
              {correctionMode ? 'Correct Shipping and Resend' : pendingExportSubId ? 'Add Shipping to Complete Export' : 'Update Customer Shipping'}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {correctionMode
                ? 'The corrected address is sent again to every vendor that refused this order.'
                : pendingExportSubId
                ? 'This order requires valid customer shipping details before it can be exported to the vendor.'
                : 'Update the customer shipping address for this placed order.'}
            </Typography>
          </Box>
          <IconButton size="small" onClick={() => setShowShippingModal(false)}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </DialogTitle>

        <DialogContent dividers sx={{ p: 3 }}>
          {shippingError && (
            <Alert severity="error" icon={<ErrorOutlineIcon fontSize="small" />} sx={{ mb: 2 }}>
              {shippingError}
            </Alert>
          )}

          {shippingSuccess && (
            <Alert severity="success" icon={<CheckCircleOutlineIcon fontSize="small" />} sx={{ mb: 2 }}>
              {shippingSuccess}
            </Alert>
          )}

          <Box
            component="form"
            id="shipping-form"
            onSubmit={handleSaveShipping}
            sx={{ display: 'flex', flexDirection: 'column', gap: 1.75 }}
          >
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 1.5 }}>
              <Box>
                <Typography sx={formLabelSx}>First Name *</Typography>
                <TextField
                  size="small"
                  required
                  fullWidth
                  value={shippingForm.customer_first_name}
                  onChange={e => setShippingForm({ ...shippingForm, customer_first_name: e.target.value })}
                  placeholder="e.g. Jane"
                />
              </Box>
              <Box>
                <Typography sx={formLabelSx}>Last Name *</Typography>
                <TextField
                  size="small"
                  required
                  fullWidth
                  value={shippingForm.customer_last_name}
                  onChange={e => setShippingForm({ ...shippingForm, customer_last_name: e.target.value })}
                  placeholder="e.g. Doe"
                />
              </Box>
            </Box>

            <Box>
              <Typography sx={formLabelSx}>Email (Optional)</Typography>
              <TextField
                size="small"
                type="email"
                fullWidth
                value={shippingForm.email}
                onChange={e => setShippingForm({ ...shippingForm, email: e.target.value })}
                placeholder="e.g. jane.doe@example.com"
              />
            </Box>

            <Box>
              <Typography sx={formLabelSx}>Address Line 1 *</Typography>
              <TextField
                size="small"
                required
                fullWidth
                value={shippingForm.address_1}
                onChange={e => setShippingForm({ ...shippingForm, address_1: e.target.value })}
                placeholder="e.g. 123 Main St"
              />
            </Box>

            <Box>
              <Typography sx={formLabelSx}>Address Line 2</Typography>
              <TextField
                size="small"
                fullWidth
                value={shippingForm.address_2}
                onChange={e => setShippingForm({ ...shippingForm, address_2: e.target.value })}
                placeholder="e.g. Suite 400"
              />
            </Box>

            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 1.5 }}>
              <Box>
                <Typography sx={formLabelSx}>City *</Typography>
                <TextField
                  size="small"
                  required
                  fullWidth
                  value={shippingForm.city}
                  onChange={e => setShippingForm({ ...shippingForm, city: e.target.value })}
                  placeholder="e.g. Austin"
                />
              </Box>
              <Box>
                <Typography sx={formLabelSx}>State *</Typography>
                <TextField
                  size="small"
                  required
                  fullWidth
                  value={shippingForm.state}
                  onChange={e => setShippingForm({ ...shippingForm, state: e.target.value })}
                  placeholder="e.g. TX"
                />
              </Box>
              <Box>
                <Typography sx={formLabelSx}>Zip Code *</Typography>
                <TextField
                  size="small"
                  required
                  fullWidth
                  value={shippingForm.zip}
                  onChange={e => setShippingForm({ ...shippingForm, zip: e.target.value })}
                  placeholder="e.g. 78701"
                />
              </Box>
            </Box>
          </Box>
        </DialogContent>

        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button
            disabled={isUpdatingShipping}
            onClick={() => setShowShippingModal(false)}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            form="shipping-form"
            variant="contained"
            disabled={isUpdatingShipping}
          >
            {isUpdatingShipping
              ? (correctionMode ? 'Sending...' : pendingExportSubId ? 'Saving & Exporting...' : 'Saving...')
              : (correctionMode ? 'Save & Send to Vendor' : pendingExportSubId ? 'Save & Export Now' : 'Save Shipping Details')}
          </Button>
        </DialogActions>
      </Dialog>

      {/* ---- Order Details Drawer ---- */}
      <Drawer
        anchor="right"
        open={!!selectedOrderId}
        onClose={() => setSelectedOrderId(null)}
        slotProps={{
          paper: {
            sx: {
              width: 720,
              maxWidth: '100%',
              p: 3,
              display: 'flex',
              flexDirection: 'column',
            },
          },
        }}
      >
        {/* Header */}
        <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', pb: 2, borderBottom: 1, borderColor: 'divider', mb: 3 }}>
          <Box>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
              Order Routing Details
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={monoSx}>
              {orderDetail?.order_id ? `${orderDetail.order_id} \u2022 ${selectedOrderId}` : selectedOrderId}
            </Typography>
          </Box>
          <IconButton size="small" onClick={() => setSelectedOrderId(null)}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </Box>

        <Box sx={{ overflowY: 'auto', flex: 1 }}>
          {/* Metadata Summary */}
          <Box sx={{ mb: 3.5 }}>
            <Typography sx={sectionTitleSx}>
              <InventoryIcon sx={{ fontSize: 14 }} /> Routing Metadata
            </Typography>
            <Box sx={detailCardSx}>
              <Box>
                <Typography sx={detailLabelSx}>Order ID</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 13, fontWeight: 600, color: 'primary.main' }}>
                  {orderDetail?.order_id || '\u2014'}
                </Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Status</Typography>
                <Box sx={{ mt: 0.25 }}>
                  <StatusChip status={orderDetail?.status ?? '...'} />
                </Box>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Buyer Order Number</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 12, fontWeight: 600, color: 'text.primary' }}>
                  {orderDetail?.buyer_order_number || orderDetail?.buyer_reference || '\u2014'}
                </Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Order Date Time (UTC)</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, ...detailValueSx }}>
                  <CalendarTodayIcon sx={{ fontSize: 13, color: 'text.disabled' }} />
                  <Typography variant="body2" sx={detailValueSx}>
                    {orderDetail?.order_date_time
                      ? formatDate(orderDetail.order_date_time)
                      : (orderDetail?.placed_at ? formatDate(orderDetail.placed_at) : '\u2014')
                    }
                  </Typography>
                </Box>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Buyer</Typography>
                <Typography sx={{ ...detailValueSx, fontWeight: 500 }}>
                  {orderDetail?.buyer_name ?? '\u2014'}
                </Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Buyer ID</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, ...detailValueSx, ...monoSx, fontSize: 11 }}>
                  <PersonIcon sx={{ fontSize: 13, color: 'text.disabled' }} />
                  <Typography variant="body2" sx={{ ...monoSx, fontSize: 11 }}>
                    {orderDetail?.buyer_id || orderDetail?.buyer_company_id || '\u2014'}
                  </Typography>
                </Box>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Company Scope</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 11 }}>
                  {orderDetail?.company_scope_reference ?? '\u2014'}
                </Typography>
              </Box>
            </Box>
          </Box>

          {/* Vendor answer to the order (TASK-047) */}
          {(orderDetail?.vendor_submissions || []).length > 0 && (
            <Box sx={{ mb: 3.5 }} data-testid="vendor-submissions">
              <Box sx={{ ...sectionTitleSx, justifyContent: 'space-between' }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                  <LocalShippingIcon sx={{ fontSize: 14 }} /> {hideVendor ? 'Order Status with Supplier' : 'Vendor Status'}
                </Box>
                {orderDetail?.can_correct_shipping && (
                  <Button size="small" variant="contained" color="warning" startIcon={<EditIcon sx={{ fontSize: 12 }} />}
                    onClick={() => handleOpenShippingModal(
                      (orderDetail.vendor_submissions as VendorSubmission[]).filter(v => v.state === 'action_needed').map(v => v.message).join(' '),
                      undefined, true)}
                    sx={{ fontSize: 11, py: 0.25, px: 1, minHeight: 'auto', textTransform: 'none' }}>
                    Correct Shipping & Resend
                  </Button>
                )}
              </Box>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                {(orderDetail.vendor_submissions as VendorSubmission[]).map(v => (
                  <Alert key={v.suborder_id} severity={submissionSeverity(v.state)} sx={{ py: 0.25 }}>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                      {partyLabel(v.suborder_id, v.vendor_name)} · {SUBMISSION_LABELS[v.state] || v.state}
                      {v.test_mode && <Chip size="small" label="Test" sx={{ ml: 1, height: 18, fontSize: 10 }} />}
                    </Typography>
                    <Typography variant="caption" sx={{ display: 'block' }}>{v.message}</Typography>
                    {v.state === 'action_needed' && !orderDetail?.can_correct_shipping && (
                      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                        Ask your company admin to correct the shipping address and resend this order.
                      </Typography>
                    )}
                  </Alert>
                ))}
              </Box>
            </Box>
          )}

          {/* Customer Details Section */}
          <Box sx={{ mb: 3.5 }}>
            <Box sx={{ ...sectionTitleSx, justifyContent: 'space-between' }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                <PersonIcon sx={{ fontSize: 14 }} /> Customer & Shipping Details
              </Box>
              {orderDetail?.status === 'placed' && (
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={<EditIcon sx={{ fontSize: 12 }} />}
                  onClick={() => handleOpenShippingModal()}
                  sx={{ fontSize: 11, py: 0.25, px: 1, minHeight: 'auto', textTransform: 'none' }}
                >
                  Edit Shipping
                </Button>
              )}
            </Box>
            <Box sx={detailCardSx}>
              <Box>
                <Typography sx={detailLabelSx}>First Name</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.first_name || orderDetail?.customer_details?.first_name || '\u2014'}</Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Last Name</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.last_name || orderDetail?.customer_details?.last_name || '\u2014'}</Typography>
              </Box>
              <Box sx={{ gridColumn: '1 / -1' }}>
                <Typography sx={detailLabelSx}>Email</Typography>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, ...detailValueSx }}>
                  <EmailIcon sx={{ fontSize: 13, color: 'text.disabled' }} />
                  <Typography variant="body2" sx={detailValueSx}>
                    {orderDetail?.email || orderDetail?.customer_details?.email || '\u2014'}
                  </Typography>
                </Box>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Address 1</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.address1 || orderDetail?.customer_details?.address1 || '\u2014'}</Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Address 2</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.address2 || orderDetail?.customer_details?.address2 || '\u2014'}</Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>City</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.city || orderDetail?.customer_details?.city || '\u2014'}</Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>State</Typography>
                <Typography sx={detailValueSx}>{orderDetail?.state || orderDetail?.customer_details?.state || '\u2014'}</Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>Zip Code</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx }}>{orderDetail?.zip_code || orderDetail?.customer_details?.zip_code || '\u2014'}</Typography>
              </Box>
            </Box>
          </Box>

          {/* Items Ordered Section */}
          <Box sx={{ mb: 3.5 }}>
            <Typography sx={sectionTitleSx}>
              <ShoppingBagIcon sx={{ fontSize: 14 }} /> Items Ordered
            </Typography>
            {isLoadingLines ? (
              <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 1 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Product / SKU</TableCell>
                      <TableCell>{hideVendor ? 'Details' : 'Vendor'}</TableCell>
                      <TableCell align="right">Qty</TableCell>
                      <TableCell align="right">MSRP</TableCell>
                      <TableCell align="right">Wholesale</TableCell>
                      <TableCell align="right">Total</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {Array.from({ length: 3 }).map((_, i) => (
                      <TableRow key={i}>
                        <TableCell><Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}><Skeleton variant="rounded" width={40} height={40} /><Box><Skeleton width={120} /><Skeleton width={80} height={12} /></Box></Box></TableCell>
                        <TableCell><Skeleton width={60} /></TableCell>
                        <TableCell align="right"><Skeleton width={20} sx={{ ml: 'auto' }} /></TableCell>
                        <TableCell align="right"><Skeleton width={50} sx={{ ml: 'auto' }} /></TableCell>
                        <TableCell align="right"><Skeleton width={50} sx={{ ml: 'auto' }} /></TableCell>
                        <TableCell align="right"><Skeleton width={50} sx={{ ml: 'auto' }} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            ) : !orderLines || orderLines.length === 0 ? (
              <Typography variant="body2" color="text.disabled" sx={{ py: 2.5 }}>
                No line items found.
              </Typography>
            ) : (
              <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 1, overflowX: 'auto' }}>
                <Table size="small" sx={{ minWidth: 620 }}>
                  <TableHead>
                    <TableRow>
                      <TableCell>Product / SKU</TableCell>
                      <TableCell>{hideVendor ? 'Details' : 'Vendor'}</TableCell>
                      <TableCell align="right">Qty</TableCell>
                      <TableCell align="right">MSRP</TableCell>
                      <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{isVendor ? 'Vendor Price' : 'Wholesale'}</TableCell>
                      <TableCell align="right">Total</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {orderLines.map((line: any) => (
                      <TableRow key={line.id}>
                        <TableCell>
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                            {line.primary_image_url ? (
                              <Box
                                component="img"
                                src={getImageUrl(line.primary_image_url, 200)}
                                alt={line.product_name}
                                sx={{
                                  width: 40,
                                  height: 40,
                                  objectFit: 'cover',
                                  borderRadius: 0.75,
                                  border: 1,
                                  borderColor: 'divider',
                                  bgcolor: 'action.hover',
                                }}
                              />
                            ) : (
                              <Box
                                sx={{
                                  width: 40,
                                  height: 40,
                                  borderRadius: 0.75,
                                  border: 1,
                                  borderColor: 'divider',
                                  bgcolor: 'action.hover',
                                  display: 'flex',
                                  alignItems: 'center',
                                  justifyContent: 'center',
                                  color: 'text.disabled',
                                }}
                              >
                                <InventoryIcon sx={{ fontSize: 20 }} />
                              </Box>
                            )}
                            <Box>
                              <Typography variant="body2" color="text.primary" sx={{ fontSize: 13, fontWeight: 500 }}>
                                {line.product_name}
                              </Typography>
                              <Typography variant="caption" color="text.disabled" sx={{ ...monoSx, fontSize: 10 }}>
                                SKU: {line.sku} | UPC: {line.upc ?? 'N/A'}
                              </Typography>
                            </Box>
                          </Box>
                        </TableCell>
                        <TableCell>
                          <Box sx={{ fontSize: 11, color: 'text.secondary' }}>
                            {(line.vendor_color || line.color) && (
                              <Typography variant="caption" component="div">
                                Color: <Box component="span" sx={{ color: 'primary.main', fontWeight: 500 }}>{line.vendor_color || line.color}</Box>
                              </Typography>
                            )}
                            <Typography variant="caption" color="text.disabled" sx={{ ...monoSx, fontSize: 10, display: 'block', mt: 0.25 }}>
                              {hideVendor ? partyLabel(line.vendor_id) : <>Vendor: {line.vendor_name || (line.vendor_id ? line.vendor_id.slice(0, 8) + '...' : '\u2014')}</>}
                            </Typography>
                          </Box>
                        </TableCell>
                        <TableCell align="right">
                          <Typography variant="body2" sx={{ fontWeight: 500 }}>{line.quantity}</Typography>
                        </TableCell>
                        <TableCell align="right">
                          <Typography variant="body2" color="text.secondary">
                            {line.msrp_snapshot ? formatCurrency(line.msrp_snapshot) : '\u2014'}
                          </Typography>
                        </TableCell>
                        <TableCell align="right">
                          <Typography variant="body2" color="text.secondary">
                            {isVendor
                              ? (line.vendor_wholesale_price != null
                                  ? formatCurrency(line.vendor_wholesale_price)
                                  : '\u2014')
                              : formatCurrency(
                                  line.buyer_wholesale_price != null
                                    ? line.buyer_wholesale_price
                                    : line.unit_price_snapshot
                                )}
                          </Typography>
                        </TableCell>
                        <TableCell align="right">
                          <Typography variant="body2" color="text.primary" sx={{ fontWeight: 500 }}>
                            {formatCurrency(orderLineTotal(line))}
                          </Typography>
                        </TableCell>
                      </TableRow>
                    ))}
                    <TableRow>
                      <TableCell colSpan={5} align="right" sx={{ fontWeight: 600 }}>Order Total</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }} data-testid="order-total">
                        {formatCurrency(orderLines.reduce((sum: number, line: PricedLine) => sum + orderLineTotal(line), 0))}
                      </TableCell>
                    </TableRow>
                    <TableRow>
                      <TableCell colSpan={5} align="right" sx={{ color: 'text.secondary', borderBottom: 0 }}>MSRP total (reference)</TableCell>
                      <TableCell align="right" sx={{ color: 'text.secondary', borderBottom: 0 }}>
                        {formatCurrency(orderLines.reduce((sum: number, line: PricedLine) => sum + (Number(line.msrp_snapshot) || 0) * line.quantity, 0))}
                      </TableCell>
                    </TableRow>
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </Box>

          {/* Shipping Information Section (8-Field Buyer Shipping Specification) */}
          {(() => {
            // A multi-vendor order has one shipment per vendor: list each instead of the first vendor's.
            const vendorShipments: VendorShipment[] = orderDetail?.suborder_shipments || []
            const multiVendor = vendorShipments.length > 1
            const perVendor = (value: (item: VendorShipment) => React.ReactNode, fallback: React.ReactNode) => !multiVendor ? fallback : (
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25 }}>
                {vendorShipments.map(item => (
                  <Typography key={item.suborder_id} variant="body2" sx={{ fontSize: 12 }}>
                    <Box component="span" sx={{ color: 'text.secondary', mr: 0.75 }}>{partyLabel(item.suborder_id, item.vendor_name)}:</Box>
                    {value(item) || '\u2014'}
                  </Typography>
                ))}
              </Box>
            )
            return (
          <Box sx={{ mb: 3.5 }} data-testid="shipping-information">
            <Typography sx={sectionTitleSx}>
              <LocalShippingIcon sx={{ fontSize: 14 }} /> Shipping Information
            </Typography>
            {multiVendor && (
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
                This order ships in {vendorShipments.length} shipments; each is listed separately.
              </Typography>
            )}
            <Box sx={detailCardSx}>
              <Box>
                <Typography sx={detailLabelSx}>1. Buyer Order Number</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx, fontWeight: 600 }}>
                  {orderDetail?.buyer_order_number || orderDetail?.buyer_reference || '\u2014'}
                </Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>2. Buyer ID</Typography>
                <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 11 }}>
                  {orderDetail?.buyer_id || orderDetail?.company_scope_reference || '\u2014'}
                </Typography>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>3. Vendor Order</Typography>
                {perVendor(item => item.vendor_order_number, <Typography sx={{ ...detailValueSx, ...monoSx }}>
                  {orderDetail?.vendor_order || '\u2014'}
                </Typography>)}
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>4. Shipping Carrier</Typography>
                {perVendor(item => item.shipping_carrier, <Typography sx={{ ...detailValueSx, fontWeight: 550, color: 'primary.main' }}>
                  {orderDetail?.shipping_carrier || (suborders && suborders[0]?.shipping_carrier) || '\u2014'}
                </Typography>)}
              </Box>
              <Box sx={{ gridColumn: '1 / -1' }}>
                <Typography sx={detailLabelSx}>5. Shipping Tracking Number</Typography>
                {perVendor(item => item.tracking_number && <Box component="span" sx={monoSx}>{item.tracking_number}</Box>,
                  <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 13, letterSpacing: '0.5px' }}>
                  {orderDetail?.shipping_tracking_number || (suborders && suborders[0]?.tracking_number) || '\u2014'}
                </Typography>)}
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>6. Order Status</Typography>
                <Box sx={{ mt: 0.25 }}>
                  <StatusChip status={orderDetail?.order_status || orderDetail?.status || '\u2014'} />
                </Box>
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>7. Shipped Date</Typography>
                {perVendor(item => item.shipped_date && formatDate(item.shipped_date), <Typography sx={detailValueSx}>
                  {(orderDetail?.shipped_date || (suborders && suborders[0]?.shipped_date))
                    ? formatDate(orderDetail?.shipped_date || suborders[0]?.shipped_date)
                    : '\u2014'}
                </Typography>)}
              </Box>
              <Box>
                <Typography sx={detailLabelSx}>8. Delivered Date</Typography>
                {perVendor(item => item.delivered_date && formatDate(item.delivered_date), <Typography sx={detailValueSx}>
                  {(orderDetail?.delivered_date || (suborders && suborders[0]?.delivered_date))
                    ? formatDate(orderDetail?.delivered_date || suborders[0]?.delivered_date)
                    : '\u2014'}
                </Typography>)}
              </Box>
              {!multiVendor && orderDetail?.shipping_info?.tracking_source && (
                <Box>
                  <Typography sx={detailLabelSx}>Tracking Source</Typography>
                  <Typography sx={{ ...detailValueSx, fontSize: 12, color: 'text.secondary' }}>
                    {orderDetail.shipping_info.tracking_source === 'manual_csv' ? 'CSV Import'
                      : orderDetail.shipping_info.tracking_source === 'vendor_api' ? 'Vendor API'
                      : orderDetail.shipping_info.tracking_source === 'easypost' ? 'EasyPost'
                      : orderDetail.shipping_info.tracking_source}
                  </Typography>
                </Box>
              )}
            </Box>
          </Box>
            )
          })()}

          {/* Suborders & Per-Vendor Shipping Section */}
          <Box sx={{ mb: 0 }}>
            <Typography sx={sectionTitleSx}>
              <LocalShippingIcon sx={{ fontSize: 14 }} /> {hideVendor ? 'Shipments' : 'Vendor Shipments'}
            </Typography>
            {isLoadingSubs ? (
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                {Array.from({ length: 2 }).map((_, i) => (
                  <Paper key={i} variant="outlined" sx={{ p: 1.5, borderRadius: 1 }}>
                    <Skeleton width="40%" height={20} />
                    <Skeleton width="70%" height={16} sx={{ mt: 0.5 }} />
                    <Skeleton width="55%" height={16} sx={{ mt: 0.5 }} />
                  </Paper>
                ))}
              </Box>
            ) : (() => {
              const shipments = orderDetail?.suborder_shipments || []
              const suborderMap: Record<string, any> = {}
              ;(suborders || []).forEach((s: any) => { suborderMap[String(s.id)] = s })
              if (shipments.length === 0 && (!suborders || suborders.length === 0)) {
                return (
                  <Typography variant="body2" color="text.disabled" sx={{ py: 2.5 }}>
                    No vendor suborders routed.
                  </Typography>
                )
              }
              const items = shipments.length > 0
                ? shipments
                : (suborders || []).map((s: any) => ({
                    suborder_id: s.id,
                    vendor_company_reference: s.vendor_company_reference,
                    vendor_name: '',
                    suborder_status: s.status,
                    fulfillment_status: '',
                    shipping_carrier: null,
                    tracking_number: null,
                    shipped_date: null,
                    delivered_date: null,
                    tracking_source: '',
                  }))
              const trackingSourceLabel = (src: string) => {
                if (src === 'manual_csv') return 'CSV Import'
                if (src === 'vendor_api') return 'Vendor API'
                if (src === 'easypost') return 'EasyPost'
                return ''
              }
              return (
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
                  {items.map((item: any) => {
                    const sub = suborderMap[item.suborder_id]
                    return (
                      <Paper key={item.suborder_id} variant="outlined" sx={{ borderRadius: 1, overflow: 'hidden' }}>
                        <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', px: 1.5, py: 1, bgcolor: 'action.hover' }}>
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <Typography sx={{ fontSize: 12, fontWeight: 600 }}>
                              {partyLabel(item.suborder_id, item.vendor_name)}
                            </Typography>
                            {!hideVendor && (
                              <Typography sx={{ ...monoSx, fontSize: 10, color: 'text.disabled' }}>
                                {item.vendor_company_reference}
                              </Typography>
                            )}
                          </Box>
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                            <StatusChip status={item.fulfillment_status || item.suborder_status || 'pending'} />
                            {sub?.status === 'placed' && (
                              <Button
                                variant="contained"
                                size="small"
                                onClick={(e) => { e.stopPropagation(); handleManualExport(sub.id) }}
                                sx={{ fontSize: 11, textTransform: 'none', py: 0.25, px: 1 }}
                              >
                                Export
                              </Button>
                            )}
                          </Box>
                        </Box>
                        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 1, px: 1.5, py: 1 }}>
                          <Box>
                            <Typography sx={detailLabelSx}>Carrier</Typography>
                            <Typography sx={{ ...detailValueSx, fontWeight: 550, color: 'primary.main' }}>
                              {item.shipping_carrier || '—'}
                            </Typography>
                          </Box>
                          <Box>
                            <Typography sx={detailLabelSx}>Tracking #</Typography>
                            <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 11 }}>
                              {item.tracking_number || '—'}
                            </Typography>
                            {(item.additional_tracking || []).map((extra: { number: string; carrier?: string; url?: string }) => (
                              <Typography key={extra.number} sx={{ ...detailValueSx, ...monoSx, fontSize: 11 }}
                                {...(extra.url ? { component: 'a', href: extra.url, target: '_blank', rel: 'noreferrer' } : {})}>
                                {extra.number}{extra.carrier ? ` (${extra.carrier})` : ''}
                              </Typography>
                            ))}
                          </Box>
                          <Box>
                            <Typography sx={detailLabelSx}>Shipped</Typography>
                            <Typography sx={detailValueSx}>
                              {item.shipped_date ? formatDate(item.shipped_date) : '—'}
                            </Typography>
                          </Box>
                          <Box>
                            <Typography sx={detailLabelSx}>Delivered</Typography>
                            <Typography sx={detailValueSx}>
                              {item.delivered_date ? formatDate(item.delivered_date) : '—'}
                            </Typography>
                          </Box>
                          {item.tracking && (
                            <Box>
                              <Typography sx={detailLabelSx}>Carrier Status</Typography>
                              <Typography sx={{ ...detailValueSx, fontWeight: 550 }}>
                                {item.tracking.status_label || '—'}
                              </Typography>
                              {item.tracking.estimated_delivery_date && !item.delivered_date && (
                                <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>
                                  Est. {formatDate(item.tracking.estimated_delivery_date)}
                                </Typography>
                              )}
                              {item.tracking.tracking_url && (
                                <Typography component="a" href={item.tracking.tracking_url} target="_blank" rel="noreferrer"
                                  sx={{ fontSize: 11, color: 'primary.main' }}>
                                  Track shipment
                                </Typography>
                              )}
                            </Box>
                          )}
                          {item.tracking_source && (
                            <Box>
                              <Typography sx={detailLabelSx}>Source</Typography>
                              <Typography sx={{ ...detailValueSx, fontSize: 11, color: 'text.secondary' }}>
                                {trackingSourceLabel(item.tracking_source)}
                              </Typography>
                            </Box>
                          )}
                          {item.vendor_order_number && (
                            <Box>
                              <Typography sx={detailLabelSx}>Vendor Order</Typography>
                              <Typography sx={{ ...detailValueSx, ...monoSx, fontSize: 11 }}>
                                {item.vendor_order_number}
                              </Typography>
                            </Box>
                          )}
                        </Box>
                      </Paper>
                    )
                  })}
                </Box>
              )
            })()}
          </Box>
        </Box>
      </Drawer>

      {/* ---- Confirm Dialog ---- */}
      <ConfirmDialog {...dialogProps} />
    </Box>
  )
}
