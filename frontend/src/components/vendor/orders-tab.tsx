"use client";

import { ShoppingBag } from "lucide-react";
import toast from "react-hot-toast";
import {
  useConfirmVendorAbaPayment,
  useUpdateVendorOrderStatus,
} from "@/src/hooks/use-vendor-orders";
import type { Order } from "@/src/types/vendor";
import { OrderRow } from "./order-row";

interface OrdersTabProps {
  orders: Order[];
}

function getNextStatus(status: Order["status"]): Order["status"] | undefined {
  switch (status) {
    case "confirmed":
      return "processing";
    case "processing":
      return "shipped";
    case "shipped":
      return "delivered";
    default:
      return undefined;
  }
}

export function OrdersTab({ orders }: OrdersTabProps) {
  const updateStatus = useUpdateVendorOrderStatus();
  const confirmAbaPayment = useConfirmVendorAbaPayment();

  async function handleAdvance(order: Order) {
    const nextStatus = getNextStatus(order.status);
    if (!nextStatus) return;
    try {
      await updateStatus.mutateAsync({ orderId: order.id, status: nextStatus });
      toast.success(`Your fulfillment was marked as ${nextStatus}.`);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not update order status.",
      );
    }
  }

  async function handleConfirmAbaPayment(order: Order) {
    if (
      !confirm(
        `Confirm that ${order.order_number} payment of ${Number(order.vendor_total).toFixed(2)} USD was received in your ABA account?`,
      )
    ) {
      return;
    }
    try {
      await confirmAbaPayment.mutateAsync(order.id);
      toast.success("ABA payment confirmed. You can now process this order.");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not confirm ABA payment.",
      );
    }
  }

  return (
    <div className="overflow-hidden rounded-xl border border-gray-100 bg-white dark:border-gray-800 dark:bg-gray-900">
      <div className="flex items-center justify-between border-b border-gray-100 p-5 dark:border-gray-800">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          Recent Orders
        </h2>
        <span className="text-sm text-gray-400">Latest 20</span>
      </div>
      {orders.length === 0 ? (
        <div className="py-16 text-center text-gray-400">
          <ShoppingBag className="mx-auto mb-2 h-10 w-10 opacity-30" />
          <p>No orders yet</p>
        </div>
      ) : (
        <div className="divide-y divide-gray-50 dark:divide-gray-800">
          {orders.map((order) => (
            <OrderRow
              key={order.fulfillment_id}
              order={order}
              isUpdating={
                updateStatus.isPending &&
                updateStatus.variables?.orderId === order.id
              }
              isConfirmingPayment={
                confirmAbaPayment.isPending &&
                confirmAbaPayment.variables === order.id
              }
              onAdvance={() => void handleAdvance(order)}
              onConfirmPayment={() => void handleConfirmAbaPayment(order)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
