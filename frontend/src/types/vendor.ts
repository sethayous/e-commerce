import type { components } from "./openapi";
import type { PaginatedResponse } from "./api";

type Schema = components["schemas"];

export type VendorTab = "overview" | "orders" | "products";
export type VendorDashboard = Schema["VendorDashboardResponse"];
export type DailyRevenuePoint = Schema["DailyRevenueResponse"];
export type MonthlyRevenuePoint = Schema["MonthlyRevenueResponse"];
export type OrderStatus = Schema["OrderStatus"];
export type Order = Schema["VendorOrderResponse"];
export type VendorProduct = Schema["VendorProductResponse"];
export type VendorProductDetail = Schema["VendorProductDetailResponse"];
export type VendorOrderListResponse = PaginatedResponse<Order>;
export type VendorProductListResponse = PaginatedResponse<VendorProduct>;
export type OrderStatusSummary = Record<string, number>;
