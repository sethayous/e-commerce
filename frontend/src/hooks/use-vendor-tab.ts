"use client";
import { useTabParam } from "./use-tab-param";
import type { VendorTab } from "@/src/types/vendor";

/** Vendor dashboard's tab state, synced to the ?tab= URL param. See useTabParam for the shared logic. */
export function useVendorTab() {
  return useTabParam<VendorTab>("/vendor", "overview");
}
