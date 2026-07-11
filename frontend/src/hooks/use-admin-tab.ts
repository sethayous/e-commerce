"use client";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import type { AdminTab } from "@/src/types/admin";

/**
 * Keeps the active admin tab in sync with the `?tab=` URL param, so the
 * current section survives a refresh and is shareable via link.
 */
export function useAdminTab() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlTab = (searchParams.get("tab") as AdminTab) || "overview";

  const [tab, setTab] = useState<AdminTab>(urlTab);

  // Re-sync if the URL's tab param changes from outside changeTab()
  // (e.g. browser back/forward).
  useEffect(() => {
    setTab(urlTab);
  }, [urlTab]);

  function changeTab(next: AdminTab) {
    setTab(next);
    router.push(`/admin?tab=${next}`, { scroll: false });
  }

  return { tab, changeTab };
}
