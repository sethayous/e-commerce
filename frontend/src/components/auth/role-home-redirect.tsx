"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getRoleHome } from "@/src/lib/auth/role-home";
import { useAuthStore } from "@/src/store/auth-store";

export function RoleHomeRedirect() {
  const router = useRouter();
  const user = useAuthStore((state) => state.user);
  const hasHydrated = useAuthStore((state) => state._hasHydrated);

  useEffect(() => {
    if (!hasHydrated || !user) return;
    if (user.role === "admin" || user.role === "super_admin" || user.role === "vendor") {
      router.replace(getRoleHome(user.role));
    }
  }, [hasHydrated, router, user]);

  return null;
}
