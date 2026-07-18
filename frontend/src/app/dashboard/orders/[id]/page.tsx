"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";
import { resolveMediaUrl } from "@/src/lib/api/client";
import { groupFulfillmentsByStore } from "@/src/lib/orders/group-fulfillments";
import {
  useHasHydrated,
  useIsAuthenticated,
} from "@/src/store/auth-store";
import type { OrderResponse, Payment, Shipment } from "@/src/types/api";
import {
  Package,
  Truck,
  CheckCircle,
  Clock,
  ChevronLeft,
  MapPin,
  AlertTriangle,
  WalletCards,
  ExternalLink,
  CalendarDays,
  LoaderCircle,
  QrCode,
} from "lucide-react";

// ── Status timeline ───────────────────────────────────────────────────────────
const STATUS_STEPS = [
  { key: "pending", label: "Order Placed", icon: Clock },
  { key: "confirmed", label: "Confirmed", icon: CheckCircle },
  { key: "processing", label: "Processing", icon: Package },
  { key: "shipped", label: "Shipped", icon: Truck },
  { key: "delivered", label: "Delivered", icon: CheckCircle },
];

function getStepIndex(status: string): number {
  const i = STATUS_STEPS.findIndex((s) => s.key === status);
  return i === -1 ? 0 : i;
}

const STATUS_COLORS: Record<string, string> = {
  pending: "text-yellow-600 bg-yellow-50 dark:bg-yellow-900/20",
  confirmed: "text-blue-600 bg-blue-50 dark:bg-blue-900/20",
  processing: "text-purple-600 bg-purple-50 dark:bg-purple-900/20",
  shipped: "text-brand-600 bg-brand-50 dark:bg-brand-900/20",
  delivered: "text-green-600 bg-green-50 dark:bg-green-900/20",
  cancelled: "text-red-600 bg-red-50 dark:bg-red-900/20",
  refunded: "text-gray-600 bg-gray-100 dark:bg-gray-800",
};

export default function OrderDetailPage() {
  const params = useParams();
  const searchParams = useSearchParams();
  const router = useRouter();
  const isAuthenticated = useIsAuthenticated();
  const hasHydrated = useHasHydrated();

  const orderId = params.id as string;
  const justPlaced = searchParams.get("success") === "true";

  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [payment, setPayment] = useState<Payment | null>(null);
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [markingAbaSubmitted, setMarkingAbaSubmitted] = useState(false);
  const orderStatus = order?.status;

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace(`/auth/login?next=/dashboard/orders/${orderId}`);
      return;
    }
    Promise.all([
      api.orders.get(orderId),
      api.payments.forOrder(orderId).catch(() => null),
      api.shipments.forOrder(orderId).catch(() => null),
    ])
      .then(([orderResponse, paymentResponse, shipmentResponse]) => {
        setOrder(orderResponse);
        setPayment(paymentResponse);
        setShipment(shipmentResponse);
      })
      .catch((error: unknown) =>
        setError(error instanceof Error ? error.message : "Order not found"),
      )
      .finally(() => setLoading(false));
  }, [hasHydrated, isAuthenticated, orderId, router]);

  // Keep the fulfillment timeline current while the order is still moving.
  useEffect(() => {
    if (!hasHydrated || !isAuthenticated || !orderStatus) return;
    if (["delivered", "cancelled", "refunded"].includes(orderStatus)) return;

    const intervalId = window.setInterval(() => {
      void api.orders
        .get(orderId)
        .then((updatedOrder) => setOrder(updatedOrder))
        .catch(() => undefined);
    }, 15_000);

    return () => window.clearInterval(intervalId);
  }, [hasHydrated, isAuthenticated, orderId, orderStatus]);

  async function handleCancel() {
    if (!confirm("Are you sure you want to cancel this order?")) return;
    setCancelling(true);
    try {
      const updated = await api.orders.cancel(orderId);
      setOrder(updated);
    } catch (error) {
      alert(error instanceof Error ? error.message : "Could not cancel order");
    } finally {
      setCancelling(false);
    }
  }

  async function handleMarkAbaSubmitted() {
    setMarkingAbaSubmitted(true);
    try {
      await api.payments.markAbaSubmitted(orderId);
      const updated = await api.orders.get(orderId);
      setOrder(updated);
      toast.success(
        "Payment submission recorded. Each vendor will verify their own ABA receipt.",
      );
    } catch (error) {
      toast.error(
        error instanceof Error
          ? error.message
          : "Could not record your ABA payment submission.",
      );
    } finally {
      setMarkingAbaSubmitted(false);
    }
  }

  if (!hasHydrated || !isAuthenticated) return <OrderDetailSkeleton />;
  if (loading) return <OrderDetailSkeleton />;
  if (error || !order)
    return (
      <div className="max-w-2xl mx-auto px-4 py-16 text-center">
        <AlertTriangle className="w-12 h-12 text-red-400 mx-auto mb-4" />
        <h1 className="font-display text-xl font-bold text-gray-900 dark:text-white mb-2">
          Order Not Found
        </h1>
        <p className="text-gray-500 mb-6">
          {error ?? "This order does not exist or belongs to another account."}
        </p>
        <Link
          href="/dashboard"
          className="text-sm font-medium text-brand-600 hover:text-brand-700"
        >
          ← Back to My Orders
        </Link>
      </div>
    );

  const storeFulfillments = groupFulfillmentsByStore(order.fulfillments);
  const isCancellable =
    ["pending", "confirmed"].includes(order.status) &&
    payment?.status !== "succeeded" &&
    payment?.status !== "partially_refunded" &&
    storeFulfillments.every((fulfillment) =>
      ["pending", "confirmed", "cancelled"].includes(fulfillment.status),
    );

  const isCancelled = order.status === "cancelled";
  const isDelivered = order.status === "delivered";

  return (
    <div className="max-w-4xl mx-auto px-4 py-8 space-y-6">
      {/* ── Success banner ─────────────────────────────────────────── */}
      {justPlaced && (
        <div className="bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-800 rounded-xl p-4 flex items-start gap-3">
          <CheckCircle className="w-5 h-5 text-green-500 mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold text-green-800 dark:text-green-300">
              Order placed successfully!
            </p>
            <p className="text-sm text-green-700 dark:text-green-400 mt-0.5">
              You&apos;ll receive a confirmation email shortly. Thank you for
              shopping with us!
            </p>
          </div>
        </div>
      )}

      {/* ── Header ─────────────────────────────────────────────────── */}
      <div className="flex items-start justify-between gap-4">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-brand-600 mb-2"
          >
            <ChevronLeft className="w-4 h-4" />
            My Orders
          </Link>
          <h1 className="font-display text-2xl font-bold text-gray-900 dark:text-white">
            Order {order.order_number}
          </h1>
          <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
            Placed{" "}
            {new Date(order.created_at).toLocaleDateString("en-US", {
              weekday: "long",
              year: "numeric",
              month: "long",
              day: "numeric",
            })}
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <span
            className={`inline-flex items-center text-sm font-semibold px-3 py-1.5 rounded-full ${STATUS_COLORS[order.status] ?? STATUS_COLORS.pending}`}
          >
            {order.status.charAt(0).toUpperCase() + order.status.slice(1)}
          </span>
          {isCancellable && (
            <button
              onClick={handleCancel}
              disabled={cancelling}
              className="text-xs text-red-600 hover:text-red-700 font-medium disabled:opacity-50"
            >
              {cancelling ? "Cancelling…" : "Cancel order"}
            </button>
          )}
        </div>
      </div>

      {/* Each vendor controls only its own fulfillment status. */}
      {!isCancelled && (
        <div className="space-y-4">
          <h2 className="font-semibold text-gray-900 dark:text-white">
            Store fulfillment progress
          </h2>
          {storeFulfillments.map((fulfillment) => {
            const currentStep = getStepIndex(fulfillment.status);
            return (
              <section
                key={fulfillment.id}
                className="rounded-xl border border-gray-100 bg-white p-6 dark:border-gray-800 dark:bg-gray-900"
              >
                <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <Link
                      href={`/stores/${fulfillment.vendor_username}`}
                      className="font-semibold text-gray-900 hover:text-brand-600 dark:text-white"
                    >
                      {fulfillment.vendor_name}
                    </Link>
                    <p className="mt-1 text-xs text-gray-500">
                      {fulfillment.items
                        .map((item) => item.product_name)
                        .join(", ")}
                    </p>
                    <p className="mt-1 text-xs capitalize text-gray-400">
                      Payment: {fulfillment.payment_status.replaceAll("_", " ")}
                    </p>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold capitalize ${STATUS_COLORS[fulfillment.status] ?? STATUS_COLORS.pending}`}
                    >
                      {fulfillment.status}
                    </span>
                    <p className="mt-1 text-sm font-bold text-gray-900 dark:text-white">
                      ${Number(fulfillment.total_amount).toFixed(2)}
                    </p>
                  </div>
                </div>
                <div className="relative">
                  <div className="absolute left-5 right-5 top-5 h-0.5 bg-gray-100 dark:bg-gray-800" />
                  <div
                    className="absolute left-5 top-5 h-0.5 bg-brand-500 transition-all duration-700"
                    style={{
                      width: `${
                        (currentStep / (STATUS_STEPS.length - 1)) *
                        (100 - 100 / STATUS_STEPS.length)
                      }%`,
                    }}
                  />
                  <div className="relative flex justify-between">
                    {STATUS_STEPS.map((step, index) => {
                      const Icon = step.icon;
                      const completed = index <= currentStep;
                      const current = index === currentStep;
                      return (
                        <div
                          key={step.key}
                          className="flex w-16 flex-col items-center gap-2"
                        >
                          <div
                            className={`flex h-10 w-10 items-center justify-center rounded-full transition-all ${
                              completed
                                ? "bg-brand-500 text-white shadow-md shadow-brand-200 dark:shadow-brand-900"
                                : "bg-gray-100 text-gray-400 dark:bg-gray-800"
                            } ${current ? "ring-4 ring-brand-100 dark:ring-brand-900" : ""}`}
                          >
                            <Icon className="h-4 w-4" />
                          </div>
                          <span
                            className={`text-center text-xs leading-tight ${
                              completed
                                ? "font-medium text-gray-900 dark:text-white"
                                : "text-gray-400"
                            }`}
                          >
                            {step.label}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </section>
            );
          })}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* ── Order items ──────────────────────────────────────────── */}
        <div className="lg:col-span-2 bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
          <h2 className="font-semibold text-gray-900 dark:text-white mb-4">
            Items ({order.items.length})
          </h2>
          <div className="space-y-4 divide-y divide-gray-50 dark:divide-gray-800">
            {order.items.map((item) => (
              <div key={item.id} className="flex gap-4 pt-4 first:pt-0">
                <div className="relative h-16 w-16 shrink-0 overflow-hidden rounded-lg bg-gray-100 dark:bg-gray-800">
                  <Image
                    src={resolveMediaUrl(item.product_image_url)}
                    alt={item.product_name}
                    fill
                    sizes="64px"
                    className="object-cover"
                  />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-gray-900 dark:text-white text-sm">
                    {item.product_name}
                  </p>
                  <p className="text-xs text-gray-400 mt-0.5">
                    SKU: {item.sku}
                  </p>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Qty: {item.quantity} × $
                    {parseFloat(item.unit_price).toFixed(2)}
                  </p>
                </div>
                <p className="font-bold text-gray-900 dark:text-white text-sm">
                  ${parseFloat(item.total_price).toFixed(2)}
                </p>
              </div>
            ))}
          </div>
        </div>

        {/* ── Summary + address ────────────────────────────────────── */}
        <div className="space-y-4">
          {/* Price breakdown */}
          <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
            <h2 className="font-semibold text-gray-900 dark:text-white mb-4">
              Summary
            </h2>
            <div className="space-y-2 text-sm">
              {[
                ["Subtotal", order.subtotal],
                [
                  "Discount",
                  `-${order.discount_amount}`,
                  parseFloat(order.discount_amount) > 0,
                ],
                ["Shipping", order.shipping_amount],
                ["Tax", order.tax_amount],
              ]
                .filter(([, , show]) => show !== false)
                .map(([label, value]) => (
                  <div key={String(label)} className="flex justify-between">
                    <span className="text-gray-500 dark:text-gray-400">
                      {String(label)}
                    </span>
                    <span
                      className={`font-medium ${String(label) === "Discount" ? "text-green-600" : "text-gray-900 dark:text-white"}`}
                    >
                      {String(label) === "Discount"
                        ? `-$${parseFloat(String(value)).toFixed(2)}`
                        : `$${parseFloat(String(value)).toFixed(2)}`}
                    </span>
                  </div>
                ))}
              <div className="border-t border-gray-100 dark:border-gray-800 pt-2 flex justify-between font-bold">
                <span className="text-gray-900 dark:text-white">Total</span>
                <span className="text-gray-900 dark:text-white">
                  ${parseFloat(order.total_amount).toFixed(2)}
                </span>
              </div>
            </div>
          </div>


          {/* Payment */}
          {payment && (
            <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
              <h2 className="font-semibold text-gray-900 dark:text-white mb-3 flex items-center gap-2">
                <WalletCards className="w-4 h-4 text-brand-500" />
                Payment
              </h2>
              <dl className="space-y-2 text-sm">
                <DetailRow label="Provider" value={payment.provider.replaceAll("_", " ")} />
                <DetailRow label="Status" value={payment.status.replaceAll("_", " ")} />
                <DetailRow
                  label="Amount"
                  value={`${payment.currency} ${parseFloat(payment.amount).toFixed(2)}`}
                />
                {parseFloat(payment.refunded_amount) > 0 && (
                  <DetailRow
                    label="Refunded"
                    value={`${payment.currency} ${parseFloat(payment.refunded_amount).toFixed(2)}`}
                  />
                )}
                {payment.provider_payment_id && (
                  <DetailRow
                    label="Reference"
                    value={payment.provider_payment_id}
                  />
                )}
              </dl>

              {payment.provider === "aba_payway" && (
                <div className="mt-5 border-t border-gray-100 pt-5 dark:border-gray-800">
                  <div className="mb-3 flex items-center gap-2">
                    <QrCode className="h-4 w-4 text-brand-500" />
                    <p className="text-sm font-semibold text-gray-900 dark:text-white">
                      Vendor ABA KHQR payments
                    </p>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {storeFulfillments.map((fulfillment) => (
                      <div
                        key={fulfillment.id}
                        className="rounded-xl border border-gray-100 p-3 dark:border-gray-800"
                      >
                        <Link
                          href={`/stores/${fulfillment.vendor_username}`}
                          className="text-sm font-semibold text-gray-900 hover:text-brand-600 dark:text-white"
                        >
                          {fulfillment.vendor_name}
                        </Link>
                        {fulfillment.aba_qr_url ? (
                          <div className="relative mx-auto mt-3 aspect-square w-full max-w-48 overflow-hidden rounded-lg bg-white p-2">
                            <Image
                              src={resolveMediaUrl(fulfillment.aba_qr_url)}
                              alt={`${fulfillment.vendor_name} ABA KHQR`}
                              fill
                              sizes="192px"
                              className="object-contain p-2"
                            />
                          </div>
                        ) : (
                          <p className="mt-3 text-xs text-red-500">
                            This store has not configured ABA KHQR.
                          </p>
                        )}
                        <p className="mt-3 text-center text-lg font-bold text-gray-900 dark:text-white">
                          USD {Number(fulfillment.total_amount).toFixed(2)}
                        </p>
                        <p className="mt-1 text-center text-xs capitalize text-gray-500">
                          {fulfillment.payment_status === "succeeded"
                            ? "Vendor verified payment"
                            : fulfillment.payment_submitted_at
                              ? "Marked sent — awaiting vendor verification"
                              : "Awaiting payment"}
                        </p>
                      </div>
                    ))}
                  </div>
                  {storeFulfillments.some(
                    (fulfillment) =>
                      fulfillment.payment_status !== "succeeded" &&
                      !fulfillment.payment_submitted_at,
                  ) && (
                    <button
                      type="button"
                      onClick={() => void handleMarkAbaSubmitted()}
                      disabled={markingAbaSubmitted}
                      className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {markingAbaSubmitted && (
                        <LoaderCircle className="h-4 w-4 animate-spin" />
                      )}
                      I have completed the ABA payments
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Shipment */}
          {shipment && (
            <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
              <h2 className="font-semibold text-gray-900 dark:text-white mb-3 flex items-center gap-2">
                <Truck className="w-4 h-4 text-brand-500" />
                Shipment
              </h2>
              <dl className="space-y-2 text-sm">
                <DetailRow label="Carrier" value={shipment.carrier} />
                {shipment.tracking_number && (
                  <DetailRow label="Tracking" value={shipment.tracking_number} />
                )}
                {shipment.estimated_delivery && (
                  <DetailRow
                    label="Estimated delivery"
                    value={new Date(shipment.estimated_delivery).toLocaleDateString()}
                    icon={<CalendarDays className="h-3.5 w-3.5" />}
                  />
                )}
                {shipment.delivered_at && (
                  <DetailRow
                    label="Delivered"
                    value={new Date(shipment.delivered_at).toLocaleDateString()}
                  />
                )}
              </dl>
              {shipment.tracking_url && (
                <a
                  href={shipment.tracking_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-brand-600 hover:text-brand-700"
                >
                  Track shipment
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          )}

          {/* Shipping address */}
          <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
            <h2 className="font-semibold text-gray-900 dark:text-white mb-3 flex items-center gap-2">
              <MapPin className="w-4 h-4 text-brand-500" />
              Shipping To
            </h2>
            <address className="not-italic text-sm text-gray-600 dark:text-gray-400 space-y-0.5">
              <p className="font-medium text-gray-900 dark:text-white">
                {order.shipping_address.full_name}
              </p>
              <p>{order.shipping_address.address_line1}</p>
              {order.shipping_address.address_line2 && (
                <p>{order.shipping_address.address_line2}</p>
              )}
              <p>
                {order.shipping_address.city}
                {order.shipping_address.state
                  ? `, ${order.shipping_address.state}`
                  : ""}{" "}
                {order.shipping_address.postal_code}
              </p>
              <p>{order.shipping_address.country}</p>
            </address>
          </div>

          {/* Notes */}
          {order.notes && (
            <div className="bg-yellow-50 dark:bg-yellow-900/20 rounded-xl border border-yellow-100 dark:border-yellow-800 p-4">
              <p className="text-xs font-semibold text-yellow-800 dark:text-yellow-300 mb-1">
                Order Notes
              </p>
              <p className="text-sm text-yellow-700 dark:text-yellow-400">
                {order.notes}
              </p>
            </div>
          )}

          {/* Actions */}
          <div className="space-y-2">
            {isDelivered && (
              <Link
                href={`/products`}
                className="block w-full text-center bg-brand-500 hover:bg-brand-600 text-white font-semibold py-2.5 rounded-xl transition-colors text-sm"
              >
                Buy Again
              </Link>
            )}
            <Link
              href="/dashboard"
              className="block w-full text-center border border-gray-200 dark:border-gray-700 text-gray-700 dark:text-gray-300 font-medium py-2.5 rounded-xl hover:bg-gray-50 dark:hover:bg-gray-800 transition-colors text-sm"
            >
              All Orders
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

function DetailRow({
  label,
  value,
  icon,
}: {
  label: string;
  value: string;
  icon?: React.ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="text-gray-500 dark:text-gray-400">{label}</dt>
      <dd className="flex min-w-0 items-center gap-1.5 text-right font-medium capitalize text-gray-900 dark:text-white">
        {icon}
        <span className="break-all">{value}</span>
      </dd>
    </div>
  );
}

function OrderDetailSkeleton() {
  return (
    <div className="max-w-4xl mx-auto px-4 py-8 space-y-6 animate-pulse">
      <div className="h-8 bg-gray-200 dark:bg-gray-800 rounded w-48" />
      <div className="h-32 bg-gray-100 dark:bg-gray-800 rounded-xl" />
      <div className="grid grid-cols-3 gap-6">
        <div className="col-span-2 h-64 bg-gray-100 dark:bg-gray-800 rounded-xl" />
        <div className="space-y-4">
          <div className="h-40 bg-gray-100 dark:bg-gray-800 rounded-xl" />
          <div className="h-32 bg-gray-100 dark:bg-gray-800 rounded-xl" />
        </div>
      </div>
    </div>
  );
}
