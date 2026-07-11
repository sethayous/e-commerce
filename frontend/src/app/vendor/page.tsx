import { Suspense } from "react";
import type { Metadata } from "next";
import { VendorDashboard } from "@/src/components/vendor/vendor-dashboard";

// Same pattern as app/admin/page.tsx: this stays a Server Component so it
// can export metadata; all interactivity lives in <VendorDashboard />.
export const metadata: Metadata = {
  title: "Vendor Portal",
};

export default function VendorPage() {
  return (
    <Suspense fallback={<div>Loading admin dashboard...</div>}>
      <VendorDashboard />
    </Suspense>
  );
}
