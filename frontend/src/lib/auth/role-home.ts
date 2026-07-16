import type { UserRole } from "@/src/types/api";

export function getRoleHome(role: UserRole | string | null | undefined): string {
  if (role === "admin" || role === "super_admin") return "/admin";
  if (role === "vendor") return "/vendor";
  return "/dashboard";
}
