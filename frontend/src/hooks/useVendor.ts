import { useCallback, useState } from "react";
import { VendorForm } from "../types/admin";
import { createVendor, toggleVendorStatus } from "../lib/admin";
import toast from "react-hot-toast";

export default function VendorSearch() {
  const [vendors, setVendors] = useState<any[]>([]);
  const [creating, setCreating] = useState(false);

  const create = useCallback(
    async (data: VendorForm, onSuccess?: () => void) => {
      setCreating(true);

      try {
        await createVendor(data);

        toast.success(`Vendor "${data.full_name}" created!`);

        onSuccess?.();

        refreshVendors();
      } catch (err: any) {
        toast.error(err?.error?.message ?? "Failed to create vendor");
      } finally {
        setCreating(false);
      }
    },
    [refreshVendors],
  );

  const toggleStatus = useCallback(
    async (id: string, isActive: boolean) => {
      try {
        await toggleVendorStatus(id, isActive);

        toast.success(isActive ? "Vendor deactivated" : "Vendor activated");

        refreshVendors();
      } catch {
        toast.error("Unable to update vendor");
      }
    },
    [refreshVendors],
  );

  return {
    creating,
    create,
    toggleStatus,
  };
}
