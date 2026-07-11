'use client'
import { useEffect, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'

/**
 * Keeps a piece of state in sync with a `?tab=` URL param, so the active
 * section of a tabbed dashboard survives a refresh and is shareable via
 * link. Shared by every tabbed dashboard (admin, vendor, ...) — each one
 * just supplies its own tab union type, base path, and default tab.
 */
export function useTabParam<T extends string>(basePath: string, defaultTab: T) {
  const router = useRouter()
  const searchParams = useSearchParams()
  const urlTab = (searchParams.get('tab') as T) || defaultTab

  const [tab, setTab] = useState<T>(urlTab)

  // Re-sync if the URL's tab param changes from outside changeTab()
  // (e.g. browser back/forward).
  useEffect(() => {
    setTab(urlTab)
  }, [urlTab])

  function changeTab(next: T) {
    setTab(next)
    router.push(`${basePath}?tab=${next}`, { scroll: false })
  }

  return { tab, changeTab }
}
