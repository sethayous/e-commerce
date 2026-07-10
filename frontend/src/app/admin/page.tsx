"use client";

import { Suspense } from "react";
import AdminDashboardClient from "./AdminDashboardClient";
import type { AdminTab } from "@/src/types/admin";

export const dynamic = "force-dynamic";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ tab?: AdminTab }>;
}) {
  const params = await searchParams;

  return (
    <Suspense fallback={<div>Loading...</div>}>
      <AdminDashboardClient initialTab={params.tab ?? "overview"} />
    </Suspense>
  );
}
