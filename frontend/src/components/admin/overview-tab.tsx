import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Store } from "lucide-react";
import type { StoreReport } from "@/src/types/admin";
import { formatCurrency } from "@/src/lib/utils/format";

interface OverviewTabProps {
  stores: StoreReport[];
  onCreateVendorClick: () => void;
}

/** Top-10 stores by revenue bar chart, or an empty state prompting vendor creation. */
export function OverviewTab({ stores, onCreateVendorClick }: OverviewTabProps) {
  if (stores.length === 0) {
    return (
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-12 text-center">
        <Store className="w-12 h-12 mx-auto mb-3 text-gray-200 dark:text-gray-700" />
        <p className="text-gray-500">
          No vendor stores yet. Create a vendor to get started.
        </p>
        <button
          onClick={onCreateVendorClick}
          className="mt-4 text-sm text-orange-500 font-medium hover:text-orange-600"
        >
          Create first vendor →
        </button>
      </div>
    );
  }

  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
      <h2 className="font-semibold text-gray-900 dark:text-white mb-5">
        Top Stores by Revenue (30d)
      </h2>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={stores.slice(0, 10)}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis dataKey="vendor_name" tick={{ fontSize: 11 }} />
          <YAxis
            tick={{ fontSize: 11 }}
            tickFormatter={(value) => `$${Number(value ?? 0)}`}
          />
          <Tooltip
            formatter={(value) => [
              formatCurrency(Number(value ?? 0)),
              "Revenue",
            ]}
          />
          <Bar dataKey="revenue" fill="#ed7620" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
