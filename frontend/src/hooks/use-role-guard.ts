'use client'
import { useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { useAuthStore } from '@/src/store/auth-store'
import { getRoleHome } from '@/src/lib/auth/role-home'

/**
 * Generic route guard shared by every role-gated dashboard (admin, vendor, ...).
 * - Waits for the Zustand auth store to rehydrate from storage before
 *   deciding anything (otherwise a logged-in user gets bounced on refresh).
 * - Redirects to /auth/login if nobody is logged in.
 * - Redirects to / if the logged-in user's role isn't in `allowedRoles`.
 *
 * Pass a module-level constant array for `allowedRoles` (see useAdminGuard
 * / useVendorGuard below) so its reference is stable across renders.
 */
export function useRoleGuard(allowedRoles: string[]) {
  const router = useRouter()
  const user = useAuthStore(s => s.user)
  const isAuthenticated = useAuthStore(s => s.user !== null)
  const hasHydrated = useAuthStore(s => s._hasHydrated)

  useEffect(() => {
    if (!hasHydrated) return
    if (!isAuthenticated) {
      router.replace('/auth/login')
      return
    }
    if (user && !allowedRoles.includes(user.role)) {
      router.replace(getRoleHome(user.role))
    }
  }, [hasHydrated, isAuthenticated, user, router, allowedRoles])

  const isAuthorized = hasHydrated && isAuthenticated && !!user && allowedRoles.includes(user.role)

  return { user, isAuthorized }
}
