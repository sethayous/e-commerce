import { Suspense } from "react";
import type { Metadata } from "next";
import { AdminDashboard } from "@/src/components/admin/admin-dashboard";

// A nice side effect of splitting the client logic out into AdminDashboard:
// this route file can now be a Server Component and export metadata,
// which the original 'use client' page.tsx couldn't do.
export const metadata: Metadata = {
  title: "Admin Panel",
};

export default function AdminPage() {
  return (
    <Suspense fallback={<div>Loading admin dashboard...</div>}>
      <AdminDashboard />
    </Suspense>
  );
}
