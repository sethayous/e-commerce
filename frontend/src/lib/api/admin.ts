import { apiFetch } from "./client";
import type {
  PlatformStats,
  StoreReport,
  StoreDetail,
  VendorListResponse,
  Vendor,
} from "@/src/types/admin";
import type { VendorForm } from "@/src/lib/validations/vendor";

/** GET platform-wide KPI numbers for the dashboard header. */
export function getAdminDashboard() {
  return apiFetch<PlatformStats>("/admin/dashboard");
}

/** GET per-vendor revenue summaries for the last `days` days. */
export function getStoreReports(days = 30) {
  return apiFetch<StoreReport[]>(`/admin/reports/stores?days=${days}`);
}

/** GET drill-down detail (daily revenue + top products) for one vendor's store. */
export function getStoreDetail(vendorId: string, days = 30) {
  return apiFetch<StoreDetail>(
    `/admin/reports/stores/${vendorId}?days=${days}`,
  );
}

/** GET the vendor accounts list. */
export function getVendors(pageSize = 100) {
  return apiFetch<VendorListResponse>(`/admin/vendors?page_size=${pageSize}`);
}

/** POST a new vendor account. */
export function createVendor(data: VendorForm) {
  return apiFetch<Vendor>("/admin/vendors", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

/** PATCH a vendor's active/inactive status. */
export function updateVendorStatus(id: string, isActive: boolean) {
  return apiFetch<Vendor>(
    `/admin/vendors/${id}/status?is_active=${!isActive}`,
    {
      method: "PATCH",
    },
  );
}
