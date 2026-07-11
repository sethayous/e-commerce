import { apiFetch, apiFetchBlob } from "./client";
import type {
  DailyRevenuePoint,
  MonthlyRevenuePoint,
  OrderStatusSummary,
  VendorDashboard,
  VendorOrderListResponse,
  VendorProductListResponse,
} from "@/src/types/vendor";

/** GET the vendor's summary KPIs (today's/monthly revenue, order + product totals). */
export function getVendorDashboard() {
  return apiFetch<VendorDashboard>("/vendor/dashboard");
}

/** GET daily revenue points for the last `days` days. */
export function getDailyRevenue(days = 30) {
  return apiFetch<DailyRevenuePoint[]>(`/vendor/revenue/daily?days=${days}`);
}

/** GET monthly revenue points for the last 12 months. */
export function getMonthlyRevenue() {
  return apiFetch<MonthlyRevenuePoint[]>("/vendor/revenue/monthly");
}

/** GET the vendor's most recent orders. */
export function getVendorOrders(pageSize = 20) {
  return apiFetch<VendorOrderListResponse>(
    `/vendor/orders?page_size=${pageSize}`,
  );
}

/** GET order counts grouped by status. */
export function getOrderSummary() {
  return apiFetch<OrderStatusSummary>("/vendor/orders/summary");
}

/** GET the vendor's products, optionally filtered by a search term. */
export function getVendorProducts({
  search,
  pageSize = 100,
}: { search?: string; pageSize?: number } = {}) {
  const query = search ? `&search=${encodeURIComponent(search)}` : "";
  return apiFetch<VendorProductListResponse>(
    `/vendor/products?page_size=${pageSize}${query}`,
  );
}

/** DELETE (deactivate) a product. */
export function deleteProduct(productId: string) {
  return apiFetch<void>(`/products/${productId}`, { method: "DELETE" });
}

/** GET a CSV export of the vendor's report for the last `days` days. */
export function exportVendorReport(days = 30) {
  return apiFetchBlob(`/vendor/reports/export?days=${days}`);
}
