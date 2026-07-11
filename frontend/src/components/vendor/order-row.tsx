import type { Order } from "@/src/types/vendor";
import { STATUS_COLOR } from "@/src/lib/constants/order-status";
import { formatCurrency } from "@/src/lib/utils/format";

interface OrderRowProps {
  order: Order;
}

/** One row in the recent-orders list. */
export function OrderRow({ order }: OrderRowProps) {
  return (
    <div className="flex items-center justify-between px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30">
      <div>
        <p className="font-mono text-sm font-bold text-gray-900 dark:text-white">
          {order.order_number}
        </p>
        <p className="text-xs text-gray-400 mt-0.5">
          {new Date(order.created_at).toLocaleDateString("en-US", {
            month: "short",
            day: "numeric",
            year: "numeric",
          })}
        </p>
      </div>
      <div className="flex items-center gap-3">
        <span
          className={`text-xs font-semibold px-2.5 py-1 rounded-full capitalize ${STATUS_COLOR[order.status] ?? ""}`}
        >
          {order.status}
        </span>
        <span className="font-bold text-sm text-gray-900 dark:text-white">
          {formatCurrency(Number(order.total_amount))}
        </span>
      </div>
    </div>
  );
}
