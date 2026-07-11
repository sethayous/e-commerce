// Shared types for the vendor dashboard feature. Kept separate from
// types/admin.ts even where shapes coincide (e.g. daily revenue points) —
// these are two independent bounded contexts that happen to look similar
// today but aren't guaranteed to stay that way.

/** The three sections of the vendor dashboard, driven by the ?tab= URL param. */
export type VendorTab = 'overview' | 'orders' | 'products'

/** Summary KPIs for the vendor dashboard header cards. */
export interface VendorDashboard {
  revenue: {
    today: number
    this_month: number
  }
  orders: {
    total: number
  }
  products: {
    total: number
  }
}

/** A single day's revenue point, used in the 30-day line chart. */
export interface DailyRevenuePoint {
  date: string
  revenue: number
}

/** A single month's revenue point, used in the 12-month bar chart. */
export interface MonthlyRevenuePoint {
  month: string
  revenue: number
}

export type OrderStatus = 'pending' | 'confirmed' | 'processing' | 'shipped' | 'delivered' | 'cancelled'

export interface Order {
  id: string
  order_number: string
  created_at: string
  status: OrderStatus
  /** Serialized as a string by the API (Decimal) — parse before formatting. */
  total_amount: string
}

/** Order counts keyed by status, e.g. { pending: 3, delivered: 12 }. */
export type OrderStatusSummary = Record<string, number>

export interface VendorProduct {
  id: string
  name: string
  sku: string
  base_price: number
  sale_price?: number | null
  stock: number
  /** Serialized as a string by the API — parse before formatting. */
  average_rating: string
  is_active: boolean
}

/** Raw shape of GET /vendor/orders — paginated, so results live under `items`. */
export interface VendorOrderListResponse {
  items: Order[]
}

/** Raw shape of GET /vendor/products — paginated, so results live under `items`. */
export interface VendorProductListResponse {
  items: VendorProduct[]
}
