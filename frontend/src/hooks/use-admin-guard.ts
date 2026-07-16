"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/src/store/auth-store";
import { getRoleHome } from '@/src/lib/auth/role-home'

const ADMIN_ROLES = ["admin", "super_admin"];

/**
 * Route guard for admin-only pages.
 * - Waits for the Zustand auth store to rehydrate from storage before
 *   deciding anything (otherwise a logged-in user gets bounced on refresh).
 * - Redirects to /auth/login if nobody is logged in.
 * - Redirects to / if the logged-in user isn't an admin/super_admin.
 *
 * Returns `isAuthorized`, which callers use to gate their data fetching
 * (via a query's `enabled` option) until every check above has passed.
 */
export function useAdminGuard() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const isAuthenticated = useAuthStore((s) => s.user !== null);
  const hasHydrated = useAuthStore((s) => s._hasHydrated);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login");
      return;
    }
    if (user && !ADMIN_ROLES.includes(user.role)) {
      router.replace(getRoleHome(user.role));
    }
  }, [hasHydrated, isAuthenticated, user, router]);

  const isAuthorized =
    hasHydrated && isAuthenticated && !!user && ADMIN_ROLES.includes(user.role);

  return { user, isAuthorized };
}
