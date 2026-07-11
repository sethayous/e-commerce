"use client";
import { useState } from "react";
import type { StoreReport } from "@/src/types/admin";
import { useStoreDetail } from "@/src/hooks/use-store-reports";
import { StoreReportRow } from "./store-report-row";

interface StoreReportsTabProps {
  stores: StoreReport[];
}

/** List of all stores; only one row's detail is expanded (and fetched) at a time. */
export function StoreReportsTab({ stores }: StoreReportsTabProps) {
  const [expandedVendorId, setExpandedVendorId] = useState<string | null>(null);
  const { data: detail } = useStoreDetail(expandedVendorId);

  function toggleExpanded(vendorId: string) {
    setExpandedVendorId((current) => (current === vendorId ? null : vendorId));
  }

  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
      <div className="p-5 border-b border-gray-100 dark:border-gray-800">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          All Stores · Last 30 Days
        </h2>
      </div>
      {stores.length === 0 ? (
        <div className="py-12 text-center text-gray-400">No stores yet</div>
      ) : (
        stores.map((store) => (
          <StoreReportRow
            key={store.vendor_id}
            store={store}
            isExpanded={expandedVendorId === store.vendor_id}
            detail={expandedVendorId === store.vendor_id ? detail : undefined}
            onToggle={() => toggleExpanded(store.vendor_id)}
          />
        ))
      )}
    </div>
  );
}
