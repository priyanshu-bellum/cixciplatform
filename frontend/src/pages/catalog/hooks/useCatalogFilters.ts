import { useState, useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'

type Prefix = 'all' | 'compat'

const paramKeys = (prefix: Prefix) => ({
  search: `${prefix}_search`,
  deviceId: `${prefix}_device_id`,
  category: prefix === 'all' ? 'all_category' : 'compatibility_category',
  brand: prefix === 'all' ? 'all_brand' : 'compatibility_brand',
  color: prefix === 'all' ? 'all_color' : 'compatibility_color',
  msrp: `${prefix}_msrp`,
  vendor: 'all_vendor',
  mapPrice: `${prefix}_map_price`,
  wholesalePrice: 'all_wholesale_price',
  wholesaleRange: `${prefix}_wholesale_range`,
})

export function useCatalogFilters(prefix: Prefix) {
  const [searchParams, setSearchParams] = useSearchParams()
  const keys = paramKeys(prefix)

  const readList = (key: string) => searchParams.get(key)?.split(',').filter(Boolean) || []
  const readStr = (key: string) => searchParams.get(key) || ''

  const [search, setSearchState] = useState(readStr(keys.search))
  const [filterDeviceId, setFilterDeviceIdState] = useState(readStr(keys.deviceId))
  const [filterCategories, setFilterCategoriesState] = useState<string[]>(readList(keys.category))
  const [filterBrands, setFilterBrandsState] = useState<string[]>(readList(keys.brand))
  const [filterColors, setFilterColorsState] = useState<string[]>(readList(keys.color))
  const [filterMsrps, setFilterMsrpsState] = useState<string[]>(readList(keys.msrp))
  const [filterVendor, setFilterVendorState] = useState(readStr(keys.vendor))
  const [filterMapPrice, setFilterMapPriceState] = useState(readStr(keys.mapPrice))
  const [filterWholesalePrice, setFilterWholesalePriceState] = useState(readStr(keys.wholesalePrice))
  const [filterWholesaleRanges, setFilterWholesaleRangesState] = useState<string[]>(readList(keys.wholesaleRange))
  const [filterStatus, setFilterStatus] = useState('')
  const [filterSellingStatus, setFilterSellingStatus] = useState('')
  const [sort, setSort] = useState('')

  // Built from the address bar, not the render's searchParams: React Router 7 applies navigations in a
  // transition, so another writer (the page reset) could otherwise drop a filter just chosen.
  const syncParam = useCallback((key: string, val: string | string[]) => {
    const newParams = new URLSearchParams(window.location.search)
    const strVal = Array.isArray(val) ? val.join(',') : val
    if (strVal) {
      newParams.set(key, strVal)
    } else {
      newParams.delete(key)
    }
    setSearchParams(newParams)
  }, [setSearchParams])

  const setSearch = useCallback((v: string) => { setSearchState(v); syncParam(keys.search, v) }, [syncParam, keys.search])
  const setFilterDeviceId = useCallback((v: string) => { setFilterDeviceIdState(v); syncParam(keys.deviceId, v) }, [syncParam, keys.deviceId])
  const setFilterCategories = useCallback((v: string[]) => { setFilterCategoriesState(v); syncParam(keys.category, v) }, [syncParam, keys.category])
  const setFilterBrands = useCallback((v: string[]) => { setFilterBrandsState(v); syncParam(keys.brand, v) }, [syncParam, keys.brand])
  const setFilterColors = useCallback((v: string[]) => { setFilterColorsState(v); syncParam(keys.color, v) }, [syncParam, keys.color])
  const setFilterMsrps = useCallback((v: string[]) => { setFilterMsrpsState(v); syncParam(keys.msrp, v) }, [syncParam, keys.msrp])
  const setFilterVendor = useCallback((v: string) => { setFilterVendorState(v); syncParam(keys.vendor, v) }, [syncParam, keys.vendor])
  const setFilterMapPrice = useCallback((v: string) => { setFilterMapPriceState(v); syncParam(keys.mapPrice, v) }, [syncParam, keys.mapPrice])
  const setFilterWholesalePrice = useCallback((v: string) => { setFilterWholesalePriceState(v); syncParam(keys.wholesalePrice, v) }, [syncParam, keys.wholesalePrice])
  const setFilterWholesaleRanges = useCallback((v: string[]) => { setFilterWholesaleRangesState(v); syncParam(keys.wholesaleRange, v) }, [syncParam, keys.wholesaleRange])

  const clearAll = useCallback(() => {
    setSearchState('')
    setFilterDeviceIdState('')
    setFilterCategoriesState([])
    setFilterBrandsState([])
    setFilterColorsState([])
    setFilterMsrpsState([])
    setFilterVendorState('')
    setFilterMapPriceState('')
    setFilterWholesalePriceState('')
    setFilterWholesaleRangesState([])
    setFilterStatus('')
    setFilterSellingStatus('')
    setSort('')
    const newParams = new URLSearchParams(window.location.search)
    Object.values(keys).forEach(k => newParams.delete(k))
    setSearchParams(newParams)
  }, [setSearchParams, keys])

  const hasActiveFilters = Boolean(
    search || filterDeviceId || filterCategories.length > 0 ||
    filterBrands.length > 0 || filterColors.length > 0 || filterMsrps.length > 0 ||
    filterVendor || filterMapPrice || filterWholesalePrice || filterWholesaleRanges.length > 0 ||
    filterStatus || filterSellingStatus
  )

  return {
    search, setSearch,
    filterDeviceId, setFilterDeviceId,
    filterStatus, setFilterStatus,
    filterSellingStatus, setFilterSellingStatus,
    filterCategories, setFilterCategories,
    filterBrands, setFilterBrands,
    filterColors, setFilterColors,
    filterMsrps, setFilterMsrps,
    filterVendor, setFilterVendor,
    filterMapPrice, setFilterMapPrice,
    filterWholesalePrice, setFilterWholesalePrice,
    filterWholesaleRanges, setFilterWholesaleRanges,
    sort, setSort,
    clearAll,
    hasActiveFilters,
  }
}
