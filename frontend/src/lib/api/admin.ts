import type {
  Customer,
  CustomerListResponse,
  PlatformStats,
  StoreDetail,
  StoreReport,
  Vendor,
  VendorListResponse,
} from "@/src/types/admin";
import type { VendorForm } from "@/src/lib/validations/vendor";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const adminApi = {
  platform: () => apiFetch<PlatformStats>("/admin/platform"),
  storeReports: (days = 30) =>
    apiFetch<StoreReport[]>(
      `/admin/reports/stores${buildQuery({ days })}`,
    ),
  storeDetail: (vendorId: string, days = 30) =>
    apiFetch<StoreDetail>(
      `/admin/reports/stores/${vendorId}${buildQuery({ days })}`,
    ),
  vendors: (
    params: {
      page?: number;
      page_size?: number;
      active_only?: boolean;
      search?: string;
    } = {},
  ) =>
    apiFetch<VendorListResponse>(`/admin/vendors${buildQuery(params)}`),
  createVendor: (data: VendorForm) =>
    apiFetch<Vendor>("/admin/vendors", {
      method: "POST",
      body: jsonBody(data),
    }),
  updateVendorStatus: (vendorId: string, isActive: boolean) =>
    apiFetch<Vendor>(`/admin/vendors/${vendorId}/status`, {
      method: "PATCH",
      body: jsonBody({ is_active: isActive }),
    }),
  customers: (
    params: {
      page?: number;
      page_size?: number;
      active_only?: boolean;
      search?: string;
    } = {},
  ) =>
    apiFetch<CustomerListResponse>(`/admin/customers${buildQuery(params)}`),
  updateCustomerStatus: (customerId: string, isActive: boolean) =>
    apiFetch<Customer>(`/admin/customers/${customerId}/status`, {
      method: "PATCH",
      body: jsonBody({ is_active: isActive }),
    }),
};

// Backward-compatible named exports used by existing hooks.
export const getAdminDashboard = adminApi.platform;
export const getStoreReports = adminApi.storeReports;
export const getStoreDetail = adminApi.storeDetail;
export const getVendors = (pageSize = 100) =>
  adminApi.vendors({ page_size: pageSize });
export const createVendor = adminApi.createVendor;
export const updateVendorStatus = adminApi.updateVendorStatus;

export const getCustomers = (pageSize = 100) =>
  adminApi.customers({ page_size: pageSize });
export const updateCustomerStatus = adminApi.updateCustomerStatus;
