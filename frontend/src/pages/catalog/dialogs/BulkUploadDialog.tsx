import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Button from '@mui/material/Button'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Select from '@mui/material/Select'
import MenuItem from '@mui/material/MenuItem'
import FormControl from '@mui/material/FormControl'
import InputLabel from '@mui/material/InputLabel'
import Alert from '@mui/material/Alert'
import IconButton from '@mui/material/IconButton'
import Stepper from '@mui/material/Stepper'
import Step from '@mui/material/Step'
import StepLabel from '@mui/material/StepLabel'
import LinearProgress from '@mui/material/LinearProgress'
import Chip from '@mui/material/Chip'
import CloseIcon from '@mui/icons-material/Close'
import CloudUploadIcon from '@mui/icons-material/CloudUpload'
import DownloadIcon from '@mui/icons-material/Download'
import { parseCSV, validateCsvRows, formatExcelDate } from '../utils'
import api from '../../../lib/apiClient'
import { previewCsvFile } from '../../../lib/csvPreview'
import TextField from '@mui/material/TextField'
import { useSupplierCompanies } from '../../../hooks/useSupplierCompanies'
import { errorText } from '../../../lib/apiErrors'

// ---------------------------------------------------------------------------
// CellInput -- inline editable table cell
// ---------------------------------------------------------------------------
function CellInput({
  value,
  onChange,
  isError,
  style,
}: {
  value: string
  onChange: (v: string) => void
  isError?: boolean
  style?: React.CSSProperties
}) {
  const [editing, setEditing] = useState(false)
  const [localVal, setLocalVal] = useState(value)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setLocalVal(value)
  }, [value])

  useEffect(() => {
    if (editing && inputRef.current) inputRef.current.focus()
  }, [editing])

  if (editing) {
    return (
      <input
        ref={inputRef}
        value={localVal}
        onChange={(e) => setLocalVal(e.target.value)}
        onBlur={() => {
          setEditing(false)
          if (localVal !== value) onChange(localVal)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            setEditing(false)
            if (localVal !== value) onChange(localVal)
          }
          if (e.key === 'Escape') {
            setEditing(false)
            setLocalVal(value)
          }
        }}
        style={{
          ...style,
          width: '100%',
          padding: '4px 6px',
          border: '1px solid var(--accent)',
          borderRadius: 4,
          background: 'var(--bg)',
          color: 'var(--text-primary)',
          fontSize: 12,
          outline: 'none',
        }}
      />
    )
  }

  return (
    <div
      onClick={() => setEditing(true)}
      style={{
        ...style,
        cursor: 'text',
        minHeight: 24,
        padding: '4px 6px',
        borderRadius: 4,
        border: isError ? '1px solid #ef4444' : '1px solid transparent',
        background: isError ? 'rgba(239,68,68,0.08)' : 'transparent',
        fontSize: 12,
        color: 'var(--text-primary)',
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
      }}
      title={value}
    >
      {value || (
        <span style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>
          empty
        </span>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
interface BulkUploadDialogProps {
  open: boolean
  onClose: () => void
  onUploaded: () => void
  user: any
  allowedCategories: string[]
  allowedColors: string[]
  allowedBrands: string[]
  dropdownsLoaded: boolean
  imagesOnly?: boolean
}

const STEPS = ['Upload & Preview CSV', 'Upload Images (ZIP)']

const UPDATE_MODE_OPTIONS = [
  { value: 'create_only', label: 'Create New Only', desc: 'Only create new products. Existing SKUs are rejected.' },
  { value: 'update_existing', label: 'Update Existing', desc: 'Only update existing products. New SKUs are rejected. Blank fields = No Change.' },
  { value: 'create_and_update', label: 'Upsert (Create & Update)', desc: 'Create new + update existing in one file. Blank fields on updates = No Change.' },
]

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------
export default function BulkUploadDialog({
  open,
  onClose,
  onUploaded,
  user,
  allowedCategories,
  allowedColors,
  allowedBrands,
  dropdownsLoaded,
  imagesOnly = false,
}: BulkUploadDialogProps) {
  const [supplierId, setSupplierId] = useState('')
  const isAdmin = !!user?.is_cixci_admin
  const { data: suppliers = [] } = useSupplierCompanies(open && isAdmin)
  const [activeStep, setActiveStep] = useState(0)

  // Step 1 state
  const [csvFile, setCsvFile] = useState<File | null>(null)
  const [csvHeaders, setCsvHeaders] = useState<string[]>([])
  const [csvPreviewRows, setCsvPreviewRows] = useState<string[][]>([])
  const [csvErrors, setCsvErrors] = useState<ReturnType<typeof validateCsvRows>>({
    hasErrors: false,
    rowErrors: {},
    cellErrors: {},
  })
  const [updateMode, setUpdateMode] = useState('create_only')
  const [exportModeNote, setExportModeNote] = useState(false)
  const isVendorUser = user?.role === 'vendor' || user?.company_type === 'vendor'
  const { data: vendorBrands } = useQuery({
    queryKey: ['vendor-approved-brands'],
    queryFn: async () => {
      const data = (await api.get('/integration/vendor-brand-relationships/', { params: { paginate: 'false' } })).data
      const rows = (Array.isArray(data) ? data : data?.results ?? []) as { brand_name: string; is_active: boolean }[]
      return rows.filter(row => row.is_active).map(row => row.brand_name)
    },
    enabled: open && isVendorUser,
    meta: { silent: true },
  })
  const [confirmed, setConfirmed] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null)
  const [importedCount, setImportedCount] = useState(0)
  const [importSummary, setImportSummary] = useState<{ created: number; updated: number; failed: number; staged: number } | null>(null)
  const [existingSkus, setExistingSkus] = useState<Set<string>>(new Set())
  const csvInputRef = useRef<HTMLInputElement>(null)

  // Step 2 state
  const [zipFile, setZipFile] = useState<File | null>(null)
  const [zipUploading, setZipUploading] = useState(false)
  const [zipError, setZipError] = useState<string | null>(null)
  const [zipSuccess, setZipSuccess] = useState<string | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const zipInputRef = useRef<HTMLInputElement>(null)

  // Reset state when dialog opens/closes
  useEffect(() => {
    if (open) {
      setActiveStep(imagesOnly ? 1 : 0)
      setCsvFile(null)
      setSupplierId('')
      setCsvHeaders([])
      setCsvPreviewRows([])
      setCsvErrors({ hasErrors: false, rowErrors: {}, cellErrors: {} })
      setUpdateMode('create_only')
      setExportModeNote(false)
      setConfirmed(false)
      setUploading(false)
      setUploadError(null)
      setUploadSuccess(null)
      setImportedCount(0)
      setImportSummary(null)
      setExistingSkus(new Set())
      setZipFile(null)
      setZipUploading(false)
      setZipError(null)
      setZipSuccess(null)
      setDragOver(false)
    }
  }, [open, imagesOnly])

  // ---------------------------------------------------------------------------
  // CSV / XLSX parsing
  // ---------------------------------------------------------------------------
  const handleCsvFileSelect = useCallback(
    async (file: File) => {
      setCsvFile(file)
      setConfirmed(false)
      setUploadError(null)
      // A file from "Export Excel" updates existing products: Create New Only would reject every row.
      const fromExport = /^CIXCI_Product_Export/i.test(file.name) && updateMode === 'create_only'
      const mode = fromExport ? 'create_and_update' : updateMode
      setExportModeNote(fromExport)
      if (fromExport) setUpdateMode(mode)
      setUploadSuccess(null)
      setImportSummary(null)

      try {
        let headers: string[] = []
        let rows: string[][] = []

        if (file.name.endsWith('.xlsx') || file.name.endsWith('.xls')) {
          const XLSX = await import('xlsx')
          const buffer = await file.arrayBuffer()
          const workbook = XLSX.read(buffer, { type: 'array' })
          const sheetName = workbook.SheetNames[0]
          const sheet = workbook.Sheets[sheetName]
          const jsonData = XLSX.utils.sheet_to_json<string[]>(sheet, {
            header: 1,
            raw: false,
            defval: '',
          })
          if (jsonData.length > 0) {
            headers = (jsonData[0] as string[]).map((h) => String(h).trim())
            rows = (jsonData.slice(1) as string[][])
              .filter((r) => r.some((c) => String(c).trim() !== ''))
              .map((r) =>
                r.map((c, ci) => {
                  const hNorm = headers[ci]?.toLowerCase().replace(/[^a-z0-9]/g, '') || ''
                  if (['launchdate', 'releasedate'].includes(hNorm)) {
                    return formatExcelDate(c)
                  }
                  return String(c ?? '').trim()
                }),
              )
          }
        } else {
          const text = await file.text()
          const parsed = parseCSV(text)
          if (parsed.length > 0) {
            headers = parsed[0]
            rows = parsed.slice(1)
          }
        }

        setCsvHeaders(headers)
        setCsvPreviewRows(rows)

        // Run validation
        const isVendor = user?.role === 'vendor' || user?.company_type === 'vendor'
        const validation = validateCsvRows(headers, rows, {
          isVendor,
          companyName: user?.company_name,
          vendorBrands,
          existingSkus,
          allowedCategories,
          allowedColors,
          allowedBrands,
          dropdownsLoaded,
          updateMode: mode,
        })
        setCsvErrors(validation)

        // Check which SKUs already exist for row labeling
        const skuColIdx = headers.findIndex(h => h.toLowerCase().replace(/[^a-z0-9]/g, '') === 'sku')
        if (skuColIdx >= 0) {
          const skus = rows.map(r => (r[skuColIdx] ?? '').trim()).filter(Boolean)
          if (skus.length > 0) {
            try {
              const vendorRef = isAdmin ? supplierId : undefined
              const payload: any = { skus }
              if (vendorRef) payload.vendor_company_reference = vendorRef
              const resp = await api.post('/catalog/products/check-skus/', payload)
              setExistingSkus(new Set(resp.data?.existing ?? []))
            } catch {
              setExistingSkus(new Set())
            }
          } else {
            setExistingSkus(new Set())
          }
        }
      } catch (err: any) {
        setUploadError(`Failed to parse file: ${err.message || 'Unknown error'}`)
        setCsvHeaders([])
        setCsvPreviewRows([])
      }
    },
    [user, allowedCategories, allowedColors, allowedBrands, vendorBrands, existingSkus, dropdownsLoaded, updateMode, isAdmin, supplierId],
  )

  // Re-validate when update mode changes
  useEffect(() => {
    if (csvHeaders.length > 0 && csvPreviewRows.length > 0) {
      const isVendor = user?.role === 'vendor' || user?.company_type === 'vendor'
      const validation = validateCsvRows(csvHeaders, csvPreviewRows, {
        isVendor,
        companyName: user?.company_name,
        vendorBrands,
        existingSkus,
        allowedCategories,
        allowedColors,
        allowedBrands,
        dropdownsLoaded,
        updateMode,
      })
      setCsvErrors(validation)
      setConfirmed(false)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [updateMode, existingSkus])

  // ---------------------------------------------------------------------------
  // Inline cell edit handler
  // ---------------------------------------------------------------------------
  const handleCellEdit = useCallback(
    (rowIdx: number, colIdx: number, newVal: string) => {
      setCsvPreviewRows((prev) => {
        const updated = prev.map((r) => [...r])
        updated[rowIdx][colIdx] = newVal
        return updated
      })

      // Re-validate after edit
      setCsvPreviewRows((latest) => {
        const isVendor = user?.role === 'vendor' || user?.company_type === 'vendor'
        const validation = validateCsvRows(csvHeaders, latest, {
          isVendor,
          companyName: user?.company_name,
          vendorBrands,
          existingSkus,
          allowedCategories,
          allowedColors,
          allowedBrands,
          dropdownsLoaded,
          updateMode,
        })
        setCsvErrors(validation)
        return latest
      })
    },
    [csvHeaders, user, allowedCategories, allowedColors, allowedBrands, vendorBrands, existingSkus, dropdownsLoaded, updateMode],
  )

  // ---------------------------------------------------------------------------
  // Step 1 submit -- CSV upload
  // ---------------------------------------------------------------------------
  const handleCsvUpload = useCallback(async () => {
    if (!csvFile) return

    setUploading(true)
    setUploadError(null)
    setUploadSuccess(null)

    try {
      const formData = new FormData()
      formData.append('file', previewCsvFile(csvFile.name, csvHeaders, csvPreviewRows))
      formData.append('update_mode', updateMode)
      if (isAdmin) {
        if (!supplierId) throw new Error('Select the supplier company before importing.')
        formData.append('vendor_company_reference', supplierId)
      }

      const res = await api.post('/catalog/products/bulk_upload/', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      const data = res.data || {}
      const created = Number(data.rows_created || 0)
      const updated = Number(data.rows_updated || 0)
      const count = created + updated || (Array.isArray(data.products) ? data.products.length
        : Number(data.imported_count ?? data.count ?? (Number(data.rows_passed || 0) + Number(data.rows_staged || 0))))
      const failed = Number(data.rows_failed || 0)
      const staged = Number(data.rows_staged || 0)
      setImportedCount(count)
      setImportSummary({ created, updated, failed, staged })
      if (count > 0) {
        const parts = []
        if (created > 0) parts.push(`${created} created`)
        if (updated > 0) parts.push(`${updated} updated`)
        if (staged > 0) parts.push(`${staged} staged for review`)
        setUploadSuccess(`${count} product(s) imported${parts.length ? ` (${parts.join(', ')})` : ''}.`)
        onUploaded()
      }
      if (failed > 0 || data.errors?.length) {
        const details = (data.errors || []).slice(0, 10).map((error: any) =>
          `Row ${error.row_number || '?'}${error.column_name ? ` (${error.column_name})` : ''}: ${error.validation_error || error.message || 'Validation failed.'}`)
        setUploadError([`${failed} row(s) failed.`, ...details].join('\n'))
      } else if (!count) {
        setUploadError('No products were imported. Review the selected file and update mode.')
      }
    } catch (err: any) {
            setUploadError(errorText(err, 'Upload failed'))
    } finally {
      setUploading(false)
    }
  }, [csvFile, csvHeaders, csvPreviewRows, updateMode, onUploaded, isAdmin, supplierId])

  // ---------------------------------------------------------------------------
  // Step 2 -- ZIP upload
  // ---------------------------------------------------------------------------
  const handleZipSelect = useCallback((file: File) => {
    setZipFile(file)
    setZipError(null)
    setZipSuccess(null)
  }, [])

  const handleZipUpload = useCallback(async () => {
    if (!zipFile) return

    setZipUploading(true)
    setZipError(null)
    setZipSuccess(null)

    try {
      const formData = new FormData()
      formData.append('file', zipFile)
      if (isAdmin && supplierId) formData.append('company_scope_reference', supplierId)

      await api.post('/media/assets/upload_zip/', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      setZipSuccess('Images uploaded successfully.')
      onUploaded()
    } catch (err: any) {
            setZipError(errorText(err, 'ZIP upload failed'))
    } finally {
      setZipUploading(false)
    }
  }, [zipFile, onUploaded, isAdmin, supplierId])

  // ---------------------------------------------------------------------------
  // Drag-and-drop handlers for ZIP
  // ---------------------------------------------------------------------------
  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(true)
  }, [])

  const handleDragLeave = useCallback(() => {
    setDragOver(false)
  }, [])

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault()
      setDragOver(false)
      const file = e.dataTransfer.files?.[0]
      if (file && (file.name.endsWith('.zip') || file.type === 'application/zip')) {
        handleZipSelect(file)
      } else {
        setZipError('Please drop a ZIP file.')
      }
    },
    [handleZipSelect],
  )

  // ---------------------------------------------------------------------------
  // Download template
  // ---------------------------------------------------------------------------
  const handleDownloadTemplate = useCallback(async () => {
    try {
      const resp = await api.get('/catalog/products/bulk-upload-template/', { responseType: 'blob' })
      const blob = new Blob([resp.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'CIXCI_Bulk_Upload_Template.xlsx'
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch {
      console.error('Failed to download template')
    }
  }, [])

  // ---------------------------------------------------------------------------
  // Derived — has a CSV been parsed?
  // ---------------------------------------------------------------------------
  const hasCsvPreview = csvHeaders.length > 0 && csvPreviewRows.length > 0

  // Per-row CREATE / UPDATE / REJECT labels
  const skuColIdx = useMemo(
    () => csvHeaders.findIndex(h => h.toLowerCase().replace(/[^a-z0-9]/g, '') === 'sku'),
    [csvHeaders],
  )

  const rowLabels = useMemo(() => {
    if (!hasCsvPreview || skuColIdx < 0) return []
    return csvPreviewRows.map(row => {
      const sku = (row[skuColIdx] ?? '').trim()
      if (!sku) return 'REJECT'
      const exists = existingSkus.has(sku)
      if (updateMode === 'create_only') return exists ? 'REJECT' : 'CREATE'
      if (updateMode === 'update_existing') return exists ? 'UPDATE' : 'REJECT'
      return exists ? 'UPDATE' : 'CREATE'
    })
  }, [hasCsvPreview, csvPreviewRows, skuColIdx, existingSkus, updateMode])

  const previewCounts = useMemo(() => {
    const counts = { create: 0, update: 0, reject: 0 }
    rowLabels.forEach(l => {
      if (l === 'CREATE') counts.create++
      else if (l === 'UPDATE') counts.update++
      else counts.reject++
    })
    return counts
  }, [rowLabels])

  // ---------------------------------------------------------------------------
  // Render
  // ---------------------------------------------------------------------------
  return (
    <Dialog
      open={open}
      onClose={onClose}
      maxWidth={hasCsvPreview ? 'lg' : 'sm'}
      fullWidth
      slotProps={{ paper: { sx: { transition: 'max-width 0.25s ease' } } }}
    >
      <DialogTitle sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', py: 1.5 }}>
        {imagesOnly ? 'Upload Product Images' : 'Bulk Upload Products'}
        <IconButton onClick={onClose} size="small">
          <CloseIcon />
        </IconButton>
      </DialogTitle>

      {/* Stepper — only for bulk (not imagesOnly), and only when on CSV step or moving between */}
      {!imagesOnly && (
        <Box sx={{ px: 3, pb: 1 }}>
          <Stepper activeStep={activeStep}>
            {STEPS.map((label) => (
              <Step key={label}>
                <StepLabel>{label}</StepLabel>
              </Step>
            ))}
          </Stepper>
        </Box>
      )}

      <DialogContent dividers sx={{ p: 2.5 }}>
        {/* ============================================================== */}
        {/* Step 1: CSV Upload & Preview                                    */}
        {/* ============================================================== */}
        {activeStep === 0 && (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
            {isAdmin && <TextField select size="small" fullWidth label="Supplier Company" value={supplierId} onChange={event => setSupplierId(event.target.value)}>
              {suppliers.map((supplier: any) => <MenuItem key={supplier.id} value={supplier.id}>{supplier.name}</MenuItem>)}
            </TextField>}
            {/* Hidden file input */}
            <input
              ref={csvInputRef}
              type="file"
              accept=".csv,.xlsx,.xls"
              style={{ display: 'none' }}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) handleCsvFileSelect(file)
                e.target.value = ''
              }}
            />

            {/* ---- Before file selected: centered drop zone ------------ */}
            {!csvFile && !uploadSuccess && (
              <Box
                onClick={() => csvInputRef.current?.click()}
                sx={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 1.5,
                  border: '2px dashed var(--border, #ccc)',
                  borderRadius: 2,
                  cursor: 'pointer',
                  p: 4,
                  transition: 'all 0.2s ease',
                  '&:hover': {
                    borderColor: 'primary.main',
                    background: 'rgba(25, 118, 210, 0.04)',
                  },
                }}
              >
                <CloudUploadIcon sx={{ fontSize: 40, color: 'var(--text-muted)' }} />
                <Typography variant="body2" color="textSecondary">
                  Drag & drop a CSV / XLSX file here, or click to browse
                </Typography>
                <Box sx={{ display: 'flex', gap: 1, mt: 0.5 }}>
                  <Button variant="outlined" size="small" startIcon={<CloudUploadIcon />}>
                    Select File
                  </Button>
                  <Button
                    variant="text"
                    size="small"
                    startIcon={<DownloadIcon />}
                    onClick={(e) => {
                      e.stopPropagation()
                      handleDownloadTemplate()
                    }}
                  >
                    Download Template
                  </Button>
                </Box>
              </Box>
            )}

            {/* ---- After file selected: toolbar + preview -------------- */}
            {(csvFile || uploadSuccess) && (
              <>
                {/* Controls bar */}
                <Box
                  sx={{
                    display: 'flex',
                    gap: 1,
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    background: 'var(--bg-elevated, #fafafa)',
                    border: '1px solid var(--border, #e0e0e0)',
                    borderRadius: 1.5,
                    px: 1.5,
                    py: 1,
                  }}
                >
                  <Button
                    variant="outlined"
                    size="small"
                    startIcon={<CloudUploadIcon />}
                    onClick={() => csvInputRef.current?.click()}
                  >
                    Change File
                  </Button>

                  <FormControl size="small" sx={{ minWidth: 210 }}>
                    <InputLabel>Import Mode</InputLabel>
                    <Select
                      value={updateMode}
                      label="Import Mode"
                      onChange={(e) => { setUpdateMode(e.target.value); setExportModeNote(false); setConfirmed(false) }}
                    >
                      {UPDATE_MODE_OPTIONS.map((opt) => (
                        <MenuItem key={opt.value} value={opt.value} title={opt.desc}>
                          {opt.label}
                        </MenuItem>
                      ))}
                    </Select>
                  </FormControl>

                  <Box sx={{ flex: 1 }} />

                  {csvFile && (
                    <Chip
                      label={csvFile.name}
                      onDelete={() => {
                        setCsvFile(null)
                        setCsvHeaders([])
                        setCsvPreviewRows([])
                        setCsvErrors({ hasErrors: false, rowErrors: {}, cellErrors: {} })
                      }}
                      size="small"
                      variant="outlined"
                    />
                  )}

                  {hasCsvPreview && (
                    <Typography variant="caption" color="textSecondary">
                      {csvPreviewRows.length} row(s)
                    </Typography>
                  )}
                </Box>

                {exportModeNote && !uploadSuccess && (
                  <Alert severity="success" sx={{ py: 0.5 }} data-testid="export-mode-note">
                    This is a CIXCI product export, so <strong>Upsert</strong> was selected: existing products are updated and new rows are created. Change the Import Mode if you need something else.
                  </Alert>
                )}

                {/* Mode description */}
                {!uploadSuccess && (
                  <Alert severity="info" sx={{ py: 0.5 }} icon={false}>
                    <strong>{UPDATE_MODE_OPTIONS.find(o => o.value === updateMode)?.label}:</strong>{' '}
                    {UPDATE_MODE_OPTIONS.find(o => o.value === updateMode)?.desc}
                    {updateMode !== 'create_only' && (
                      <Typography variant="caption" sx={{ display: 'block', mt: 0.5, color: 'text.secondary' }}>
                        Blank fields on existing products will be preserved (not overwritten). Zero is treated as an explicit value.
                      </Typography>
                    )}
                  </Alert>
                )}

                {/* Pre-import row classification summary */}
                {hasCsvPreview && !uploadSuccess && !confirmed && rowLabels.length > 0 && (
                  <Box sx={{
                    display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap',
                    px: 1.5, py: 0.75, borderRadius: 1,
                    background: 'var(--bg-elevated, #fafafa)',
                    border: '1px solid var(--border, #e0e0e0)',
                    fontSize: 12,
                  }}>
                    <Typography variant="caption" sx={{ fontWeight: 600 }}>Preview:</Typography>
                    {previewCounts.create > 0 && (
                      <Chip label={`${previewCounts.create} Create`} size="small"
                        sx={{ bgcolor: '#e8f5e9', color: '#2e7d32', fontWeight: 600, fontSize: 11, height: 22 }} />
                    )}
                    {previewCounts.update > 0 && (
                      <Chip label={`${previewCounts.update} Update`} size="small"
                        sx={{ bgcolor: '#e3f2fd', color: '#1565c0', fontWeight: 600, fontSize: 11, height: 22 }} />
                    )}
                    {previewCounts.reject > 0 && (
                      <Chip label={`${previewCounts.reject} Reject`} size="small"
                        sx={{ bgcolor: '#ffebee', color: '#d32f2f', fontWeight: 600, fontSize: 11, height: 22 }} />
                    )}
                  </Box>
                )}

                {/* Import summary */}
                {uploadSuccess && importSummary && (
                  <Alert severity="success" sx={{ py: 1 }}>
                    <Typography variant="subtitle2" sx={{ mb: 0.5 }}>Import Complete</Typography>
                    <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', fontSize: 13 }}>
                      {importSummary.created > 0 && <span>Created: <strong>{importSummary.created}</strong></span>}
                      {importSummary.updated > 0 && <span>Updated: <strong>{importSummary.updated}</strong></span>}
                      {importSummary.staged > 0 && <span>Review: <strong>{importSummary.staged}</strong></span>}
                      {importSummary.failed > 0 && <span style={{ color: '#d32f2f' }}>Failed: <strong>{importSummary.failed}</strong></span>}
                    </Box>
                    <Button size="small" variant="text" sx={{ mt: 1 }} onClick={() => setActiveStep(1)}>
                      Upload Product Images (ZIP)
                    </Button>
                  </Alert>
                )}

                {/* Alerts */}
                {uploadError && <Alert severity="error" sx={{ py: 0.5, whiteSpace: 'pre-line' }}>{uploadError}</Alert>}
                {uploadSuccess && !importSummary && <Alert severity="success" sx={{ py: 0.5 }}>{uploadSuccess}</Alert>}
                {csvErrors.hasErrors && (
                  <Alert severity="warning" sx={{ py: 0.5 }}>
                    Validation errors found. Fix highlighted cells before confirming.
                  </Alert>
                )}
                {confirmed && !uploading && !uploadSuccess && (
                  <Alert severity="info" sx={{ py: 1 }}>
                    <Typography variant="subtitle2" sx={{ mb: 0.5 }}>Confirm Import</Typography>
                    <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', fontSize: 13 }}>
                      <span>Total: <strong>{csvPreviewRows.length}</strong></span>
                      {previewCounts.create > 0 && <span style={{ color: '#2e7d32' }}>Create: <strong>{previewCounts.create}</strong></span>}
                      {previewCounts.update > 0 && <span style={{ color: '#1565c0' }}>Update: <strong>{previewCounts.update}</strong></span>}
                      {previewCounts.reject > 0 && <span style={{ color: '#d32f2f' }}>Reject: <strong>{previewCounts.reject}</strong></span>}
                    </Box>
                    <Typography variant="caption" sx={{ display: 'block', mt: 0.5, color: 'text.secondary' }}>
                      Click <strong>Apply {UPDATE_MODE_OPTIONS.find(o => o.value === updateMode)?.label}</strong> to commit.
                      {updateMode !== 'create_only' && ' Blank fields on existing products will not be overwritten.'}
                    </Typography>
                  </Alert>
                )}

                {/* Preview table */}
                {hasCsvPreview && (
                  <Box sx={{ overflow: 'auto', maxHeight: 400, border: '1px solid var(--border)', borderRadius: 1 }}>
                    <table style={{ borderCollapse: 'collapse', width: '100%', fontSize: 12 }}>
                      <thead>
                        <tr>
                          <th
                            style={{
                              position: 'sticky',
                              top: 0,
                              background: 'var(--bg-elevated, #f5f5f5)',
                              padding: '6px 8px',
                              textAlign: 'left',
                              borderBottom: '2px solid var(--border)',
                              fontSize: 11,
                              fontWeight: 600,
                              minWidth: 30,
                              zIndex: 1,
                            }}
                          >
                            #
                          </th>
                          <th
                            style={{
                              position: 'sticky',
                              top: 0,
                              background: 'var(--bg-elevated, #f5f5f5)',
                              padding: '6px 8px',
                              textAlign: 'center',
                              borderBottom: '2px solid var(--border)',
                              fontSize: 11,
                              fontWeight: 600,
                              minWidth: 60,
                              zIndex: 1,
                            }}
                          >
                            Action
                          </th>
                          {csvHeaders.map((h, i) => (
                            <th
                              key={i}
                              style={{
                                position: 'sticky',
                                top: 0,
                                background: 'var(--bg-elevated, #f5f5f5)',
                                padding: '6px 8px',
                                textAlign: 'left',
                                borderBottom: '2px solid var(--border)',
                                fontSize: 11,
                                fontWeight: 600,
                                whiteSpace: 'nowrap',
                                minWidth: 100,
                                zIndex: 1,
                              }}
                            >
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {csvPreviewRows.map((row, rowIdx) => (
                          <tr key={rowIdx}>
                            <td
                              style={{
                                padding: '2px 8px',
                                borderBottom: '1px solid var(--border)',
                                color: 'var(--text-muted)',
                                fontSize: 11,
                                verticalAlign: 'top',
                              }}
                            >
                              {rowIdx + 1}
                              {csvErrors.rowErrors[rowIdx] && (
                                <span
                                  style={{ color: '#ef4444', marginLeft: 4, cursor: 'help' }}
                                  title={csvErrors.rowErrors[rowIdx].join('\n')}
                                >
                                  !
                                </span>
                              )}
                            </td>
                            <td
                              style={{
                                padding: '2px 4px',
                                borderBottom: '1px solid var(--border)',
                                textAlign: 'center',
                                verticalAlign: 'top',
                              }}
                            >
                              {rowLabels[rowIdx] && (
                                <span
                                  style={{
                                    display: 'inline-block',
                                    padding: '1px 6px',
                                    borderRadius: 4,
                                    fontSize: 10,
                                    fontWeight: 600,
                                    letterSpacing: 0.5,
                                    color: '#fff',
                                    background:
                                      rowLabels[rowIdx] === 'CREATE' ? '#2e7d32'
                                      : rowLabels[rowIdx] === 'UPDATE' ? '#1565c0'
                                      : '#d32f2f',
                                  }}
                                >
                                  {rowLabels[rowIdx]}
                                </span>
                              )}
                            </td>
                            {csvHeaders.map((_, colIdx) => (
                              <td
                                key={colIdx}
                                style={{
                                  padding: '1px 2px',
                                  borderBottom: '1px solid var(--border)',
                                  verticalAlign: 'top',
                                }}
                              >
                                <CellInput
                                  value={row[colIdx] ?? ''}
                                  onChange={(v) => handleCellEdit(rowIdx, colIdx, v)}
                                  isError={!!csvErrors.cellErrors[`${rowIdx}-${colIdx}`]}
                                />
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </Box>
                )}

                {/* Row error details */}
                {Object.keys(csvErrors.rowErrors).length > 0 && (
                  <Box sx={{ maxHeight: 120, overflow: 'auto' }}>
                    {Object.entries(csvErrors.rowErrors).map(([rowIdx, errors]) => (
                      <Alert key={rowIdx} severity="error" sx={{ mb: 0.5, py: 0, fontSize: 12 }}>
                        <strong>Row {Number(rowIdx) + 1}:</strong> {errors.join(' | ')}
                      </Alert>
                    ))}
                  </Box>
                )}

                {uploading && <LinearProgress />}
              </>
            )}
          </Box>
        )}

        {/* ============================================================== */}
        {/* Step 2: ZIP Image Upload                                        */}
        {/* ============================================================== */}
        {activeStep === 1 && (
          <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
            {importedCount > 0 && !imagesOnly && (
              <Alert severity="info" sx={{ py: 0.5 }}>
                {importedCount} product(s) imported. Upload a ZIP of product images to match them.
              </Alert>
            )}

            {imagesOnly && (
              <Typography variant="body2" color="textSecondary" sx={{ mb: 0.5 }}>
                Upload a ZIP file containing product images. Images are matched by filename (e.g. SKU.jpg).
              </Typography>
            )}

            {/* Drag-and-drop zone */}
            <Box
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              onClick={() => zipInputRef.current?.click()}
              sx={{
                width: '100%',
                py: 5,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 1,
                border: dragOver ? '2px dashed var(--accent, #1976d2)' : '2px dashed var(--border, #ccc)',
                borderRadius: 2,
                cursor: 'pointer',
                background: dragOver ? 'rgba(25, 118, 210, 0.04)' : 'transparent',
                transition: 'all 0.2s ease',
                '&:hover': {
                  borderColor: 'primary.main',
                  background: 'rgba(25, 118, 210, 0.04)',
                },
              }}
            >
              <CloudUploadIcon sx={{ fontSize: 40, color: 'var(--text-muted)' }} />
              <Typography variant="body2" color="textSecondary">
                Drag & drop a ZIP file here, or click to browse
              </Typography>
              <Typography variant="caption" color="textSecondary">
                Supported format: .zip
              </Typography>
            </Box>

            <input
              ref={zipInputRef}
              type="file"
              accept=".zip"
              style={{ display: 'none' }}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) handleZipSelect(file)
                e.target.value = ''
              }}
            />

            {zipFile && (
              <Chip
                label={zipFile.name}
                onDelete={() => {
                  setZipFile(null)
                  setZipError(null)
                  setZipSuccess(null)
                }}
                size="small"
                variant="outlined"
              />
            )}

            {zipError && <Alert severity="error" sx={{ py: 0.5 }}>{zipError}</Alert>}
            {zipSuccess && <Alert severity="success" sx={{ py: 0.5 }}>{zipSuccess}</Alert>}
            {zipUploading && <LinearProgress />}
          </Box>
        )}
      </DialogContent>

      <DialogActions sx={{ px: 2.5, py: 1.5 }}>
        {activeStep === 1 && !imagesOnly && (
          <Button onClick={() => setActiveStep(0)} disabled={zipUploading}>
            Back
          </Button>
        )}
        <Box sx={{ flex: 1 }} />
        <Button onClick={onClose} disabled={uploading || zipUploading}>
          {uploadSuccess || zipSuccess ? 'Done' : 'Cancel'}
        </Button>
        {activeStep === 0 && csvFile && !uploadSuccess && !confirmed && (
          <Button
            variant="contained"
            color="warning"
            onClick={() => setConfirmed(true)}
            disabled={!csvFile || uploading || csvErrors.hasErrors}
          >
            Confirm Import ({csvPreviewRows.length} rows)
          </Button>
        )}
        {activeStep === 0 && csvFile && !uploadSuccess && confirmed && (
          <Button
            variant="contained"
            onClick={handleCsvUpload}
            disabled={!csvFile || uploading}
          >
            {uploading ? 'Applying...' : `Apply ${UPDATE_MODE_OPTIONS.find(o => o.value === updateMode)?.label}`}
          </Button>
        )}
        {activeStep === 1 && (
          <Button
            variant="contained"
            onClick={handleZipUpload}
            disabled={!zipFile || zipUploading}
          >
            {zipUploading ? 'Uploading...' : 'Upload ZIP'}
          </Button>
        )}
      </DialogActions>
    </Dialog>
  )
}
