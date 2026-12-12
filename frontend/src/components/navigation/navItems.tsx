// Sidebar sections per role; also the "Pages" group of the global search (TASK-082).
import DashboardIcon from '@mui/icons-material/DashboardOutlined'
import SmartphoneIcon from '@mui/icons-material/SmartphoneOutlined'
import ShoppingBagIcon from '@mui/icons-material/ShoppingBagOutlined'
import AttachMoneyIcon from '@mui/icons-material/AttachMoney'
import InventoryIcon from '@mui/icons-material/Inventory2Outlined'
import LocalShippingIcon from '@mui/icons-material/LocalShippingOutlined'
import ReceiptIcon from '@mui/icons-material/ReceiptLongOutlined'
import ShoppingCartIcon from '@mui/icons-material/ShoppingCartOutlined'
import NotificationsIcon from '@mui/icons-material/NotificationsOutlined'
import ImageIcon from '@mui/icons-material/ImageOutlined'
import CollectionsIcon from '@mui/icons-material/CollectionsOutlined'
import BarChartIcon from '@mui/icons-material/BarChartOutlined'
import PowerIcon from '@mui/icons-material/PowerOutlined'
import RocketIcon from '@mui/icons-material/RocketLaunchOutlined'
import PublicIcon from '@mui/icons-material/Public'

export const NAV = [
  {
    label: 'Core',
    items: [
      { to: '/', icon: <DashboardIcon fontSize="small" />, label: 'Dashboard' },
      { to: '/devices', icon: <SmartphoneIcon fontSize="small" />, label: 'Device Catalog' },
      { to: '/catalog', icon: <ShoppingBagIcon fontSize="small" />, label: 'Product Catalog' },
      { to: '/pricing', icon: <AttachMoneyIcon fontSize="small" />, label: 'Pricing' },
      { to: '/regions', icon: <PublicIcon fontSize="small" />, label: 'Regions' },
    ],
  },
  {
    label: 'Commerce',
    items: [
      { to: '/orders', icon: <InventoryIcon fontSize="small" />, label: 'Orders' },
      { to: '/fulfillment', icon: <LocalShippingIcon fontSize="small" />, label: 'Fulfillment' },
      { to: '/invoicing', icon: <ReceiptIcon fontSize="small" />, label: 'Invoice' },
      { to: '/procurement', icon: <ShoppingCartIcon fontSize="small" />, label: 'Procurement' },
    ],
  },
  {
    label: 'Platform',
    items: [
      { to: '/notifications', icon: <NotificationsIcon fontSize="small" />, label: 'Notifications' },
      { to: '/media', icon: <ImageIcon fontSize="small" />, label: 'Media' },
      { to: '/product-images', icon: <CollectionsIcon fontSize="small" />, label: 'Product Images' },
      { to: '/analytics', icon: <BarChartIcon fontSize="small" />, label: 'Analytics' },
      { to: '/integration', icon: <PowerIcon fontSize="small" />, label: 'Integration' },
      { to: '/launch', icon: <RocketIcon fontSize="small" />, label: 'Launch' },
    ],
  },
]

type NavUser = { is_cixci_admin?: boolean; company_type?: string } | null | undefined

// Sidebar sections the user's role sees; also the "Pages" group of the global search.
export function visibleNav(user: NavUser) {
  const isCixciAdmin = user?.is_cixci_admin || user?.company_type === 'cixci_internal'
  const isBuyer = user?.company_type === 'buyer'
  const isVendor = user?.company_type === 'vendor'
  return NAV.map(section => {
    const items = section.items.filter(item => {
      if (isCixciAdmin) {
        return ['/', '/devices', '/catalog', '/orders', '/fulfillment', '/invoicing', '/integration', '/analytics', '/notifications', '/regions', '/media', '/product-images'].includes(item.to)
      }
      if (isBuyer) {
        return ['/', '/devices', '/catalog', '/orders', '/fulfillment', '/invoicing', '/notifications', '/integration', '/product-images'].includes(item.to)
      }
      if (isVendor) {
        return ['/', '/catalog', '/orders', '/fulfillment', '/invoicing', '/notifications', '/regions', '/media'].includes(item.to)
      }
      return true
    })
    return { ...section, items }
  }).filter(section => section.items.length > 0)
}

