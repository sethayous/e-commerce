import { ShoppingBag } from "lucide-react";
import type { Order } from "@/src/types/vendor";
import { OrderRow } from "./order-row";

interface OrdersTabProps {
  orders: Order[];
}

/** Recent orders list (latest 20, eagerly loaded with the rest of the dashboard). */
export function OrdersTab({ orders }: OrdersTabProps) {
  return (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
      <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex items-center justify-between">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          Recent Orders
        </h2>
        <span className="text-sm text-gray-400">Latest 20</span>
      </div>
      {orders.length === 0 ? (
        <div className="py-16 text-center text-gray-400">
          <ShoppingBag className="w-10 h-10 mx-auto mb-2 opacity-30" />
          <p>No orders yet</p>
        </div>
      ) : (
        <div className="divide-y divide-gray-50 dark:divide-gray-800">
          {orders.map((o) => (
            <OrderRow key={o.id} order={o} />
          ))}
        </div>
      )}
    </div>
  );
}
