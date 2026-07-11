"use client";
import { useMutation } from "@tanstack/react-query";
import { exportVendorReport } from "@/src/lib/api/vendor";
import { downloadBlob } from "@/src/lib/utils/download";

/** Fetches and downloads a CSV of the vendor's report for the given period (default: last 30 days). */
export function useExportReport() {
  return useMutation({
    mutationFn: async (days: number = 30) => {
      const blob = await exportVendorReport(days);
      const filename = `vendor_report_${new Date().toISOString().slice(0, 10)}.csv`;
      downloadBlob(blob, filename);
    },
  });
}
