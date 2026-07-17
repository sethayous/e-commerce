import type {
  DailyRevenuePoint,
  MonthlyRevenuePoint,
  OrderStatus,
  OrderStatusSummary,
  VendorDashboard,
  VendorOrderListResponse,
  VendorProductDetail,
  VendorProductListResponse,
  VendorStoreProfile,
} from "@/src/types/vendor";
import { apiFetch, apiFetchBlob, buildQuery } from "./client";

export const vendorApi = {
  dashboard: () => apiFetch<VendorDashboard>("/vendor/dashboard"),
  dailyRevenue: (days = 30) =>
    apiFetch<DailyRevenuePoint[]>(
      `/vendor/revenue/daily${buildQuery({ days })}`,
    ),
  monthlyRevenue: (months = 12) =>
    apiFetch<MonthlyRevenuePoint[]>(
      `/vendor/revenue/monthly${buildQuery({ months })}`,
    ),
  orders: (
    params: { page?: number; page_size?: number; status?: OrderStatus } = {},
  ) =>
    apiFetch<VendorOrderListResponse>(
      `/vendor/orders${buildQuery(params)}`,
    ),
  profile: () => apiFetch<VendorStoreProfile>("/vendor/profile"),
  uploadAvatar: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return apiFetch<VendorStoreProfile>("/vendor/profile/avatar", {
      method: "POST",
      body,
    });
  },
  uploadAbaQr: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return apiFetch<VendorStoreProfile>("/vendor/profile/aba-qr", {
      method: "POST",
      body,
    });
  },
  orderSummary: () =>
    apiFetch<OrderStatusSummary>("/vendor/orders/summary"),
  updateOrderStatus: (orderId: string, status: OrderStatus) =>
    apiFetch<{ id: string; status: OrderStatus }>(
      `/vendor/orders/${orderId}/status`,
      {
        method: "PATCH",
        body: JSON.stringify({ status }),
      },
    ),
  confirmAbaPayment: (orderId: string) =>
    apiFetch<{
      order_id: string;
      fulfillment_id: string;
      status: OrderStatus;
      payment_status: string;
    }>(`/vendor/orders/${orderId}/confirm-aba-payment`, { method: "POST" }),
  products: (
    params: { page?: number; page_size?: number; search?: string } = {},
  ) =>
    apiFetch<VendorProductListResponse>(
      `/vendor/products${buildQuery(params)}`,
    ),
  product: (productId: string) =>
    apiFetch<VendorProductDetail>(`/vendor/products/${productId}`),
  exportReport: (days = 30) =>
    apiFetchBlob(`/vendor/reports/export${buildQuery({ days })}`),
};

export const getVendorDashboard = vendorApi.dashboard;
export const getDailyRevenue = vendorApi.dailyRevenue;
export const getMonthlyRevenue = () => vendorApi.monthlyRevenue(12);
export const getVendorOrders = (pageSize = 20) =>
  vendorApi.orders({ page_size: pageSize });
export const getOrderSummary = vendorApi.orderSummary;
export const getVendorProfile = vendorApi.profile;
export const uploadVendorAvatar = vendorApi.uploadAvatar;
export const uploadVendorAbaQr = vendorApi.uploadAbaQr;
export const confirmVendorAbaPayment = vendorApi.confirmAbaPayment;
export const updateVendorOrderStatus = vendorApi.updateOrderStatus;
export const getVendorProducts = ({
  search,
  pageSize = 100,
}: { search?: string; pageSize?: number } = {}) =>
  vendorApi.products({ search, page_size: pageSize });
export const getVendorProduct = vendorApi.product;
export const deleteProduct = (productId: string) =>
  apiFetch<void>(`/products/${productId}`, { method: "DELETE" });
export const exportVendorReport = vendorApi.exportReport;
