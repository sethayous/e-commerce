import type { OrderStatusSummary } from "@/src/types/vendor";
import { STATUS_COLOR } from "@/src/lib/constants/order-status";

interface OrderStatusBreakdownProps {
  summary: OrderStatusSummary;
}

/** Row of pills showing order counts per status (pending, shipped, etc). */
export function OrderStatusBreakdown({ summary }: OrderStatusBreakdownProps) {
  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
      <p className="text-sm font-semibold text-gray-700 dark:text-gray-300 mb-3">
        Order Status Breakdown
      </p>
      <div className="flex flex-wrap gap-2">
        {Object.entries(summary).map(([status, count]) => (
          <span
            key={status}
            className={`px-3 py-1 rounded-full text-xs font-medium capitalize ${STATUS_COLOR[status] ?? "bg-gray-100 text-gray-600"}`}
          >
            {status}: {count}
          </span>
        ))}
      </div>
    </div>
  );
}
