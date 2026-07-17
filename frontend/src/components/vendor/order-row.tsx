import { LoaderCircle, ShieldCheck } from "lucide-react";
import type { Order } from "@/src/types/vendor";
import { STATUS_COLOR } from "@/src/lib/constants/order-status";
import { formatCurrency } from "@/src/lib/utils/format";

interface OrderRowProps {
  order: Order;
  isUpdating: boolean;
  isConfirmingPayment: boolean;
  onAdvance: () => void;
  onConfirmPayment: () => void;
}

function getActionLabel(status: Order["status"]): string | undefined {
  switch (status) {
    case "confirmed":
      return "Start Processing";
    case "processing":
      return "Mark Shipped";
    case "shipped":
      return "Mark Delivered";
    default:
      return undefined;
  }
}

export function OrderRow({
  order,
  isUpdating,
  isConfirmingPayment,
  onAdvance,
  onConfirmPayment,
}: OrderRowProps) {
  const action = getActionLabel(order.status);
  const needsAbaConfirmation =
    order.payment_provider === "aba_payway" &&
    order.payment_status !== "succeeded";

  return (
    <div className="flex flex-col gap-4 px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <p className="font-mono text-sm font-bold text-gray-900 dark:text-white">
          {order.order_number}
        </p>
        <p className="mt-0.5 text-xs text-gray-400">
          {new Date(order.created_at).toLocaleDateString("en-US", {
            month: "short",
            day: "numeric",
            year: "numeric",
          })}
        </p>
        <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
          {order.items.map((item) => item.product_name).join(", ")}
        </p>
        <p className="mt-1 text-xs capitalize text-gray-400">
          Payment: {order.payment_provider?.replaceAll("_", " ") ?? "not set"} ·{" "}
          {order.payment_status.replaceAll("_", " ")}
        </p>
        {order.payment_submitted_at && order.payment_status !== "succeeded" && (
          <p className="mt-1 text-xs font-medium text-amber-600 dark:text-amber-400">
            Customer marked the ABA payment as sent
          </p>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3 sm:justify-end">
        <span
          className={`rounded-full px-2.5 py-1 text-xs font-semibold capitalize ${STATUS_COLOR[order.status] ?? ""}`}
        >
          {order.status}
        </span>
        <span className="text-sm font-bold text-gray-900 dark:text-white">
          {formatCurrency(Number(order.vendor_total))}
        </span>
        {needsAbaConfirmation ? (
          <button
            type="button"
            onClick={onConfirmPayment}
            disabled={isConfirmingPayment}
            className="inline-flex min-w-40 items-center justify-center gap-2 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isConfirmingPayment ? (
              <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <ShieldCheck className="h-3.5 w-3.5" />
            )}
            Confirm ABA payment
          </button>
        ) : action ? (
          <button
            type="button"
            onClick={onAdvance}
            disabled={isUpdating}
            className="inline-flex min-w-32 items-center justify-center gap-2 rounded-lg bg-brand-500 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isUpdating && <LoaderCircle className="h-3.5 w-3.5 animate-spin" />}
            {action}
          </button>
        ) : (
          <span className="text-xs text-gray-400">
            {order.status === "pending"
              ? "Awaiting payment"
              : order.status === "delivered"
                ? "Completed"
                : "No actions available"}
          </span>
        )}
      </div>
    </div>
  );
}
