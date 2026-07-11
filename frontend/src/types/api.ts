/**
 * Shared TypeScript type definitions matching the backend Pydantic schemas.
 * Single source of truth for all API data shapes on the frontend.
 */

// ── Shared ─────────────────────────────────────────────────────────────────────
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

// ── Auth ───────────────────────────────────────────────────────────────────────
export interface RegisterRequest {
  email: string;
  username: string;
  password: string;
  full_name: string;
  phone?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export type UserRole = "customer" | "vendor" | "admin" | "super_admin";

export interface UserResponse {
  id: string;
  email: string;
  username: string;
  full_name: string;
  phone?: string;
  role: UserRole;
  is_active: boolean;
  is_email_verified: boolean;
  avatar_url?: string;
  created_at: string;
}

// ── Products ───────────────────────────────────────────────────────────────────
export interface ProductImage {
  id: string;
  url: string;
  alt_text?: string;
  is_primary: boolean;
  sort_order: number;
}

export interface ProductVariant {
  id: string;
  name: string;
  sku: string;
  price_modifier: string;
  attributes?: Record<string, string>;
  stock_quantity: number;
  is_active: boolean;
}

export interface ProductListItem {
  id: string;
  name: string;
  slug: string;
  base_price: string;
  sale_price?: string;
  average_rating: string;
  review_count: number;
  is_featured: boolean;
  primary_image?: string;
}

export interface ProductDetail extends ProductListItem {
  description?: string;
  short_description?: string;
  sku: string;
  view_count: number;
  attributes?: Record<string, unknown>;
  images: ProductImage[];
  variants: ProductVariant[];
  created_at: string;
}

export interface Category {
  id: string;
  name: string;
  slug: string;
  parent_id: string | null;
  description?: string;
}

// ── Cart ───────────────────────────────────────────────────────────────────────
export interface CartItem {
  id: string;
  product_id: string;
  variant_id?: string;
  quantity: number;
  unit_price: string;
  total_price: string;
}

export interface CartResponse {
  id: string;
  items: CartItem[];
  subtotal: string;
  coupon_code?: string;
}

// ── Orders ─────────────────────────────────────────────────────────────────────
export interface CheckoutRequest {
  shipping_address: {
    full_name: string;
    address_line1: string;
    address_line2?: string;
    city: string;
    state?: string;
    country: string;
    postal_code: string;
    phone?: string;
  };
  coupon_code?: string;
  notes?: string;
  payment_provider?: string;
}

export interface OrderItem {
  id: string;
  product_id: string;
  product_name: string;
  sku: string;
  quantity: number;
  unit_price: string;
  total_price: string;
}

export type OrderStatus =
  | "pending"
  | "confirmed"
  | "processing"
  | "shipped"
  | "delivered"
  | "cancelled"
  | "refunded";

export interface OrderResponse {
  id: string;
  order_number: string;
  status: OrderStatus;
  subtotal: string;
  discount_amount: string;
  tax_amount: string;
  shipping_amount: string;
  total_amount: string;
  shipping_address: Record<string, string>;
  notes?: string;
  items: OrderItem[];
  created_at: string;
}

// ── Recommendations ────────────────────────────────────────────────────────────
export interface RecommendationItem {
  product_id: string;
  score: number;
  strategy: string;
}

export interface RecommendationResponse {
  recommendations: RecommendationItem[];
  count: number;
}

// ── Analytics (Admin) ──────────────────────────────────────────────────────────
export interface RevenueSummary {
  period_days: number;
  total_revenue: number;
  order_count: number;
  average_order_value: number;
  daily_breakdown: Array<{
    date: string;
    orders: number;
    revenue: number;
  }>;
}

export interface FunnelMetrics {
  period_days: number;
  stages: Array<{
    name: string;
    count: number;
    conversion_rate: number;
  }>;
  cart_abandonment_rate: number;
}

export interface DashboardOverview {
  revenue_7d: number;
  revenue_30d: number;
  orders_30d: number;
  aov_30d: number;
  new_customers_30d: number;
  active_customers_30d: number;
  funnel: FunnelMetrics;
  top_products: Array<{
    product_id: string;
    product_name: string;
    units_sold: number;
    revenue: number;
  }>;
}
