'use client'
import { useRoleGuard } from './use-role-guard'

const VENDOR_ROLES = ['vendor', 'admin', 'super_admin']

/** Route guard for vendor-portal pages. See useRoleGuard for the shared redirect logic. */
export function useVendorGuard() {
  return useRoleGuard(VENDOR_ROLES)
}
