import type { components } from "./openapi";
import type { PaginatedResponse, PaymentProvider, PaymentStatus } from "./api";

type Schema = components["schemas"];

export type VendorTab = "overview" | "orders" | "products" | "store";
export type VendorDashboard = Schema["VendorDashboardResponse"];
export type DailyRevenuePoint = Schema["DailyRevenueResponse"];
export type MonthlyRevenuePoint = Schema["MonthlyRevenueResponse"];
export type OrderStatus = Schema["OrderStatus"];
export interface VendorOrderItem {
  id: string;
  product_id: string;
  variant_id?: string | null;
  product_name: string;
  variant_name?: string | null;
  sku: string;
  quantity: number;
  unit_price: string;
  total_price: string;
}
export interface Order {
  id: string;
  fulfillment_id: string;
  order_number: string;
  status: OrderStatus;
  payment_status: PaymentStatus;
  payment_provider?: PaymentProvider | null;
  payment_submitted_at?: string | null;
  vendor_total: string;
  total_amount: string;
  shipping_address: Record<string, string>;
  created_at: string;
  items: VendorOrderItem[];
}
export interface VendorStoreProfile {
  id: string;
  username: string;
  full_name: string;
  avatar_url?: string | null;
  aba_qr_url?: string | null;
}
export type VendorProduct = Schema["VendorProductResponse"];
export type VendorProductDetail = Schema["VendorProductDetailResponse"];
export type VendorOrderListResponse = PaginatedResponse<Order>;
export type VendorProductListResponse = PaginatedResponse<VendorProduct>;
export type OrderStatusSummary = Record<string, number>;
