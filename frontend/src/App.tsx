import { lazy, Suspense, useEffect, useRef } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider, QueryCache, MutationCache } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import CircularProgress from '@mui/material/CircularProgress'

import { CixciThemeProvider } from './theme/ThemeProvider'
import { SnackbarProvider, useSnackbar } from './components/feedback/SnackbarProvider'
import ErrorBoundary from './components/feedback/ErrorBoundary'
import { useAuthStore } from './stores/authStore'
import AppLayout from './components/AppLayout'
import LoginPage from './pages/LoginPage'
import NotFoundPage from './pages/NotFoundPage'
import { errorText } from './lib/apiErrors'
import { MaintenanceGate } from './components/maintenance/MaintenanceGate'

// Each page is its own code file, loaded the first time it opens (a deploy that removed an old
// file reloads the page once, see main.tsx).
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const DevicesPage = lazy(() => import('./pages/DevicesPage'))
const CatalogPage = lazy(() => import('./pages/catalog'))
const PricingPage = lazy(() => import('./pages/PricingPage'))
const OrdersPage = lazy(() => import('./pages/OrdersPage'))
const FulfillmentPage = lazy(() => import('./pages/FulfillmentPage'))
const InvoicingPage = lazy(() => import('./pages/InvoicingPage'))
const ProcurementPage = lazy(() => import('./pages/ProcurementPage'))
const NotificationsPage = lazy(() => import('./pages/NotificationsPage'))
const MediaPage = lazy(() => import('./pages/MediaPage'))
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage'))
const IntegrationPage = lazy(() => import('./pages/IntegrationPage'))
const LaunchPage = lazy(() => import('./pages/LaunchPage'))
const CompanyUsersPage = lazy(() => import('./pages/CompanyUsersPage'))
const RegionalPage = lazy(() => import('./pages/RegionalPage'))
const SettingsPage = lazy(() => import('./pages/StubPages').then(module => ({ default: module.SettingsPage })))
const BuyerProductImagesPage = lazy(() => import('./pages/BuyerProductImagesPage'))
const ConfirmEmailPage = lazy(() => import('./pages/ConfirmEmailPage'))
const ResetPasswordPage = lazy(() => import('./pages/ResetPasswordPage'))
const VendorCatalogPage = lazy(() => import('./pages/VendorCatalogPage'))
const AccessPage = lazy(() => import('./pages/AccessPage'))
// Marketing Studio is its own full-screen place, outside the app layout.
const StudioApp = lazy(() => import('./pages/studio/StudioApp'))

const pageFallback = <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh' }}><CircularProgress /></Box>

function extractErrorMessage(error: unknown): string {
  return errorText(error, 'An unexpected error occurred')
}

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, initialized } = useAuthStore()
  if (!initialized) return <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh' }}><CircularProgress /></Box>
  if (!user) return <Navigate to="/login" replace />
  return <>{children}</>
}

function RequireRole({ children, allow }: { children: React.ReactNode; allow: (user: any) => boolean }) {
  const { user, initialized } = useAuthStore()
  if (!initialized) return <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh' }}><CircularProgress /></Box>
  if (!user) return <Navigate to="/login" replace />
  if (!allow(user)) return <Navigate to="/" replace />
  return <>{children}</>
}

function AppWithQuery() {
  const { showSnackbar } = useSnackbar()
  const { fetchMe } = useAuthStore()

  const queryClientRef = useRef<QueryClient | null>(null)
  if (!queryClientRef.current) {
    queryClientRef.current = new QueryClient({
      defaultOptions: {
        queries: { retry: 1, staleTime: 30_000 },
      },
      queryCache: new QueryCache({
        onError: (error, query) => {
          // Skip showing error if the query opted out via meta.silent
          if (query.meta?.silent) return
          // Don't show errors for 401s (handled by auth redirect)
          if ((error as any)?.response?.status === 401) return
          const msg = (query.meta?.errorMessage as string) || extractErrorMessage(error)
          showSnackbar(msg, 'error')
        },
      }),
      mutationCache: new MutationCache({
        onError: (error, _variables, _context, mutation) => {
          if (mutation.meta?.silent) return
          if ((error as any)?.response?.status === 401) return
          const msg = (mutation.meta?.errorMessage as string) || extractErrorMessage(error)
          showSnackbar(msg, 'error')
        },
      }),
    })
  }

  useEffect(() => { void fetchMe() }, [fetchMe])

  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible' && localStorage.getItem('refresh')) {
        void fetchMe()
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => document.removeEventListener('visibilitychange', handleVisibilityChange)
  }, [fetchMe])

  return (
    <QueryClientProvider client={queryClientRef.current}>
      <BrowserRouter>
        <MaintenanceGate>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/confirm-email" element={<Suspense fallback={pageFallback}><ConfirmEmailPage /></Suspense>} />
          <Route path="/reset-password" element={<Suspense fallback={pageFallback}><ResetPasswordPage /></Suspense>} />
          <Route path="/" element={<RequireAuth><ErrorBoundary><AppLayout /></ErrorBoundary></RequireAuth>}>
            <Route index element={<DashboardPage />} />
            <Route path="devices" element={<DevicesPage />} />
            <Route path="catalog" element={<CatalogPage />} />
            <Route path="catalog/products/:productId" element={<CatalogPage />} />
            <Route path="pricing" element={<PricingPage />} />
            <Route path="orders" element={<OrdersPage />} />
            <Route path="fulfillment" element={<FulfillmentPage />} />
            <Route path="invoicing" element={<InvoicingPage />} />
            <Route path="procurement" element={<ProcurementPage />} />
            <Route path="notifications" element={<NotificationsPage />} />
            <Route path="media" element={<MediaPage />} />
            <Route path="product-images" element={<BuyerProductImagesPage />} />
            <Route path="analytics" element={<AnalyticsPage />} />
            <Route path="integration" element={<IntegrationPage />} />
            <Route path="launch" element={<LaunchPage />} />
            <Route path="regions" element={<RegionalPage />} />
            <Route path="users" element={<CompanyUsersPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="access" element={<RequireRole allow={user => user.is_cixci_admin}><AccessPage /></RequireRole>} />
            <Route path="settings/vendor-integrations" element={<RequireRole allow={user => user.is_cixci_admin}><VendorCatalogPage /></RequireRole>} />
            <Route path="settings/vendor-integrations/:vendorId" element={<RequireRole allow={user => user.is_cixci_admin}><VendorCatalogPage /></RequireRole>} />
          </Route>
          <Route path="/studio/*" element={<RequireAuth><ErrorBoundary><Suspense fallback={pageFallback}><StudioApp /></Suspense></ErrorBoundary></RequireAuth>} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
        </MaintenanceGate>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default function App() {
  return (
    <CixciThemeProvider>
      <SnackbarProvider>
        <AppWithQuery />
      </SnackbarProvider>
    </CixciThemeProvider>
  )
}
