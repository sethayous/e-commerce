import { useMemo } from "react";

export function useFilteredVendors(vendors: any[], search: string) {
  return useMemo(() => {
    return vendors.filter(
      (v) =>
        v.full_name.toLowerCase().includes(search.toLowerCase()) ||
        v.email.toLowerCase().includes(search.toLowerCase()),
    );
  }, [vendors, search]);
}
