"use client";
import { useState } from "react";
import { Search } from "lucide-react";
import type { Vendor } from "@/src/types/admin";
import { VendorListItem } from "./vendor-list-item";

interface VendorsTabProps {
  vendors: Vendor[];
  onToggleStatus: (id: string, isActive: boolean) => void;
}

/** Vendor accounts list with a local, client-side name/email search filter. */
export function VendorsTab({ vendors, onToggleStatus }: VendorsTabProps) {
  const [search, setSearch] = useState("");

  const filteredVendors = vendors.filter(
    (v) =>
      v.full_name.toLowerCase().includes(search.toLowerCase()) ||
      v.email.toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
      <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex gap-3 items-center justify-between flex-wrap">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          Vendor Accounts
        </h2>
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="search"
            placeholder="Search vendors…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-orange-500"
          />
        </div>
      </div>
      {filteredVendors.length === 0 ? (
        <div className="py-12 text-center text-gray-400">No vendors found</div>
      ) : (
        filteredVendors.map((v) => (
          <VendorListItem
            key={v.id}
            vendor={v}
            onToggleStatus={onToggleStatus}
          />
        ))
      )}
    </div>
  );
}
