import { useCallback } from "react";
import { VendorForm } from "../types/admin";

export const BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export const authHeaders = () => ({
  Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
  "Content-Type": "application/json",
});

export async function getStoreDetail(vendorId: string) {
  const res = await fetch(`${BASE}/admin/reports/stores/${vendorId}?days=30`, {
    headers: authHeaders(),
  });

  if (!res.ok) {
    throw new Error("Failed to load store detail");
  }

  return res.json();
}

export async function createVendor(data: VendorForm) {
  const res = await fetch(`${BASE}/admin/vendors`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(data),
  });

  if (!res.ok) {
    throw await res.json();
  }

  return res.json();
}

export async function toggleVendorStatus(id: string, isActive: boolean) {
  const res = await fetch(
    `${BASE}/admin/vendors/${id}/status?is_active=${!isActive}`,
    {
      method: "PATCH",
      headers: authHeaders(),
    },
  );

  if (!res.ok) {
    throw new Error("Failed to update vendor");
  }

  return res.json();
}
