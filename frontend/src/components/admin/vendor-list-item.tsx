import { UserCheck, UserX } from "lucide-react";
import type { Vendor } from "@/src/types/admin";
import { getInitial } from "@/src/lib/utils/format";

interface VendorListItemProps {
  vendor: Vendor;
  onToggleStatus: (id: string, isActive: boolean) => void;
}

/** One row in the vendor accounts list, with an active/inactive toggle. */
export function VendorListItem({
  vendor,
  onToggleStatus,
}: VendorListItemProps) {
  return (
    <div className="flex items-center justify-between px-5 py-4 border-b border-gray-50 dark:border-gray-800 last:border-0 hover:bg-gray-50 dark:hover:bg-gray-800/30">
      <div className="flex items-center gap-3">
        <div className="w-9 h-9 rounded-full bg-orange-100 flex items-center justify-center text-orange-600 font-bold text-sm">
          {getInitial(vendor.full_name)}
        </div>
        <div>
          <p className="font-medium text-sm text-gray-900 dark:text-white">
            {vendor.full_name}
          </p>
          <p className="text-xs text-gray-400">{vendor.email}</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span
          className={`text-xs px-2 py-1 rounded-full font-medium ${
            vendor.is_active
              ? "bg-green-100 text-green-700"
              : "bg-gray-100 text-gray-500"
          }`}
        >
          {vendor.is_active ? "Active" : "Inactive"}
        </span>
        <button
          onClick={() => onToggleStatus(vendor.id, vendor.is_active)}
          className={`p-1.5 rounded-lg ${
            vendor.is_active
              ? "text-gray-400 hover:text-red-500"
              : "text-gray-400 hover:text-green-500"
          }`}
        >
          {vendor.is_active ? (
            <UserX className="w-4 h-4" />
          ) : (
            <UserCheck className="w-4 h-4" />
          )}
        </button>
      </div>
    </div>
  );
}
