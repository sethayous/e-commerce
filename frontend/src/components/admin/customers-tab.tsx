"use client";

import { useState } from "react";
import { Search, UserCheck, UserX } from "lucide-react";
import type { Customer } from "@/src/types/admin";
import { getInitial } from "@/src/lib/utils/format";

interface CustomersTabProps {
  customers: Customer[];
  onToggleStatus: (id: string, isActive: boolean) => void;
}

export function CustomersTab({
  customers,
  onToggleStatus,
}: CustomersTabProps) {
  const [search, setSearch] = useState("");
  const term = search.trim().toLowerCase();
  const filtered = customers.filter(
    (customer) =>
      customer.full_name.toLowerCase().includes(term) ||
      customer.email.toLowerCase().includes(term) ||
      customer.username.toLowerCase().includes(term),
  );

  return (
    <div className="overflow-hidden rounded-xl border border-gray-100 bg-white dark:border-gray-800 dark:bg-gray-900">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-100 p-5 dark:border-gray-800">
        <div>
          <h2 className="font-semibold text-gray-900 dark:text-white">
            Customer Accounts
          </h2>
          <p className="mt-0.5 text-xs text-gray-400">
            Account changes update automatically every few seconds.
          </p>
        </div>
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
          <input
            type="search"
            placeholder="Search customers…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            className="w-full rounded-lg border border-gray-200 bg-white py-2 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-800"
          />
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="py-12 text-center text-gray-400">No customers found</div>
      ) : (
        filtered.map((customer) => (
          <div
            key={customer.id}
            className="flex items-center justify-between border-b border-gray-50 px-5 py-4 last:border-0 hover:bg-gray-50 dark:border-gray-800 dark:hover:bg-gray-800/30"
          >
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-100 text-sm font-bold text-blue-600">
                {getInitial(customer.full_name)}
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-gray-900 dark:text-white">
                  {customer.full_name}
                </p>
                <p className="truncate text-xs text-gray-400">
                  {customer.email} · @{customer.username}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <span
                className={`rounded-full px-2 py-1 text-xs font-medium ${
                  customer.is_active
                    ? "bg-green-100 text-green-700"
                    : "bg-gray-100 text-gray-500"
                }`}
              >
                {customer.is_active ? "Active" : "Inactive"}
              </span>
              <button
                type="button"
                onClick={() =>
                  onToggleStatus(customer.id, customer.is_active)
                }
                aria-label={
                  customer.is_active
                    ? "Deactivate customer"
                    : "Activate customer"
                }
                className="rounded-lg p-1.5 text-gray-400 hover:text-orange-500"
              >
                {customer.is_active ? (
                  <UserX className="h-4 w-4" />
                ) : (
                  <UserCheck className="h-4 w-4" />
                )}
              </button>
            </div>
          </div>
        ))
      )}
    </div>
  );
}
