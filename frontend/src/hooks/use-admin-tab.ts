"use client";

import { useRouter, useSearchParams } from "next/navigation";
import type { AdminTab } from "@/src/types/admin";

export function useAdminTab() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const tab = (searchParams.get("tab") as AdminTab) || "overview";

  function changeTab(next: AdminTab) {
    router.push(`/admin?tab=${next}`, { scroll: false });
  }

  return { tab, changeTab };
}
