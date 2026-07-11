// Shared types for the admin dashboard feature.
// Keeping these in one place means the API layer, hooks, and components
// all agree on the exact same shape instead of drifting apart over time.

/** The four sections of the admin dashboard, driven by the ?tab= URL param. */
export type AdminTab = 'overview' | 'vendors' | 'create-vendor' | 'store-reports'

/** Platform-wide KPI numbers shown in the header cards. */
export interface PlatformStats {
  vendors: number
  customers: number
  products: number
  revenue_30d: number
  orders_30d: number
}

/** One row in the store-reports list: a per-vendor revenue summary. */
export interface StoreReport {
  vendor_id: string
  vendor_name: string
  revenue: number
  product_count: number
  order_count: number
}

/** A single day's revenue point, used in the drill-down mini bar chart. */
export interface DailyRevenuePoint {
  date: string
  revenue: number
}

/** A best-selling product entry within a store's drill-down detail. */
export interface TopProduct {
  name: string
  revenue: number
}

/** Drill-down detail shown when a store-report row is expanded. */
export interface StoreDetail {
  daily_revenue: DailyRevenuePoint[]
  top_products: TopProduct[]
}

/** A vendor account as returned by the admin vendors endpoint. */
export interface Vendor {
  id: string
  full_name: string
  email: string
  is_active: boolean
  username?: string
  phone?: string
}

/** Raw shape of GET /admin/vendors — paginated, so results live under `items`. */
export interface VendorListResponse {
  items: Vendor[]
}
