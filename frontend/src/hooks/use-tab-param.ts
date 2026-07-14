"use client";

import { useRouter, useSearchParams } from "next/navigation";

export function useTabParam<T extends string>(basePath: string, defaultTab: T) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const tab = (searchParams.get("tab") as T) || defaultTab;

  function changeTab(next: T) {
    router.push(`${basePath}?tab=${next}`, { scroll: false });
  }

  return { tab, changeTab };
}
