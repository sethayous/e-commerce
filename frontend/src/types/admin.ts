import type { components } from "./openapi";
import type { PaginatedResponse } from "./api";

type Schema = components["schemas"];

export type AdminTab =
  | "overview"
  | "vendors"
  | "create-vendor"
  | "store-reports";

export type PlatformStats = Schema["PlatformMetricsResponse"];
export type StoreReport = Schema["StoreSummaryResponse"];
export type StoreDetail = Schema["StoreDetailResponse"];
export type DailyRevenuePoint = Schema["DailyRevenuePoint"];
export type TopProduct = Schema["TopProductPoint"];
export type Vendor = Schema["UserResponse"];
export type VendorListResponse = PaginatedResponse<Vendor>;
