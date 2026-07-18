"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { api } from "@/src/lib/api-client";
import { resolveMediaUrl } from "@/src/lib/api/client";
import { groupFulfillmentsByStore } from "@/src/lib/orders/group-fulfillments";
import {
  useHasHydrated,
  useIsAuthenticated,
  useUser,
} from "@/src/store/auth-store";
import type { OrderResponse } from "@/src/types/api";
import type { LucideIcon } from "lucide-react";
import {
  Package,
  Clock,
  CheckCircle,
  XCircle,
  Truck,
  ShoppingBag,
  ArrowRight,
  Heart,
  CreditCard,
  MapPin,
  UserRound,
} from "lucide-react";

const STATUS_CONFIG: Record<
  string,
  { label: string; color: string; Icon: LucideIcon }
> = {
  pending: {
    label: "Pending",
    color: "text-yellow-600 bg-yellow-50 dark:bg-yellow-900/20",
    Icon: Clock,
  },
  confirmed: {
    label: "Confirmed",
    color: "text-blue-600   bg-blue-50   dark:bg-blue-900/20",
    Icon: CheckCircle,
  },
  processing: {
    label: "Processing",
    color: "text-purple-600 bg-purple-50 dark:bg-purple-900/20",
    Icon: Package,
  },
  shipped: {
    label: "Shipped",
    color: "text-orange-600 bg-orange-50 dark:bg-orange-900/20",
    Icon: Truck,
  },
  delivered: {
    label: "Delivered",
    color: "text-green-600  bg-green-50  dark:bg-green-900/20",
    Icon: CheckCircle,
  },
  cancelled: {
    label: "Cancelled",
    color: "text-red-600    bg-red-50    dark:bg-red-900/20",
    Icon: XCircle,
  },
};

export default function CustomerDashboardPage() {
  const router = useRouter();
  const isAuthenticated = useIsAuthenticated();
  const hasHydrated = useHasHydrated();
  const user = useUser();
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login?next=/dashboard");
      return;
    }

    let active = true;
    const loadOrders = async () => {
      try {
        const response = await api.orders.list({ page: 1 });
        if (active) setOrders(response.items);
      } finally {
        if (active) setLoading(false);
      }
    };

    void loadOrders();
    const intervalId = window.setInterval(() => void loadOrders(), 10_000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [hasHydrated, isAuthenticated, router]);

  if (!hasHydrated || !isAuthenticated) return null;

  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
          My Orders
        </h1>
        <p className="text-sm text-gray-500 mt-0.5">
          Welcome back, {user?.full_name?.split(" ")[0]}
        </p>
      </div>

      {/* Quick actions */}
      <div className="mb-8 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {[
          {
            href: "/products",
            label: "Browse Products",
            icon: ShoppingBag,
            color:
              "bg-orange-50 text-orange-600 dark:bg-orange-900/20 dark:text-orange-400",
          },
          {
            href: "/deals",
            label: "View Deals 🔥",
            icon: Package,
            color:
              "bg-red-50     text-red-600     dark:bg-red-900/20     dark:text-red-400",
          },
          {
            href: "/dashboard/wishlist",
            label: "My Wishlist",
            icon: Heart,
            color:
              "bg-pink-50 text-pink-600 dark:bg-pink-900/20 dark:text-pink-400",
          },
          {
            href: "/dashboard/addresses",
            label: "Addresses",
            icon: MapPin,
            color:
              "bg-emerald-50 text-emerald-600 dark:bg-emerald-900/20 dark:text-emerald-400",
          },
          {
            href: "/dashboard/payment-methods",
            label: "Payment Methods",
            icon: CreditCard,
            color:
              "bg-blue-50 text-blue-600 dark:bg-blue-900/20 dark:text-blue-400",
          },
          {
            href: "/dashboard/profile",
            label: "My Profile",
            icon: UserRound,
            color:
              "bg-gray-50 text-gray-600 dark:bg-gray-800 dark:text-gray-400",
          },
        ].map(({ href, label, icon: Icon, color }) => (
          <Link
            key={href}
            href={href}
            className={`flex items-center gap-3 p-4 rounded-xl border border-gray-100 dark:border-gray-800 hover:shadow-sm transition-shadow bg-white dark:bg-gray-900`}
          >
            <div className={`p-2 rounded-lg ${color}`}>
              <Icon className="w-4 h-4" />
            </div>
            <span className="text-sm font-medium text-gray-700 dark:text-gray-300">
              {label}
            </span>
            <ArrowRight className="w-3.5 h-3.5 text-gray-400 ml-auto" />
          </Link>
        ))}
      </div>

      {/* Orders list */}
      <h2 className="text-lg font-semibold text-gray-900 dark:text-white mb-4">
        Order History
      </h2>
      {loading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div
              key={i}
              className="h-24 rounded-xl bg-gray-100 dark:bg-gray-800 animate-pulse"
            />
          ))}
        </div>
      ) : orders.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-16 gap-4 text-center bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800">
          <Package className="w-14 h-14 text-gray-200 dark:text-gray-700" />
          <h3 className="font-semibold text-gray-900 dark:text-white">
            No orders yet
          </h3>
          <p className="text-sm text-gray-500">
            When you place an order, it will appear here.
          </p>
          <Link
            href="/products"
            className="mt-1 bg-orange-500 hover:bg-orange-600 text-white font-semibold px-6 py-2.5 rounded-xl text-sm transition-colors"
          >
            Start Shopping
          </Link>
        </div>
      ) : (
        <div className="space-y-3">
          {orders.map((order) => {
            const cfg = STATUS_CONFIG[order.status] ?? STATUS_CONFIG.pending;
            const Icon = cfg.Icon;
            return (
              <Link
                key={order.id}
                href={`/dashboard/orders/${order.id}`}
                className="block bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5 hover:shadow-sm hover:border-gray-200 dark:hover:border-gray-700 transition-all"
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="flex min-w-0 flex-1 gap-4">
                    <div className="relative h-16 w-16 shrink-0 overflow-hidden rounded-lg bg-gray-100 dark:bg-gray-800">
                      <Image
                        src={resolveMediaUrl(order.items[0]?.product_image_url)}
                        alt={order.items[0]?.product_name ?? "Order product"}
                        fill
                        sizes="64px"
                        className="object-cover"
                      />
                    </div>
                    <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-3 mb-1">
                      <span className="font-mono text-sm font-bold text-gray-900 dark:text-white">
                        {order.order_number}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full ${cfg.color}`}
                      >
                        <Icon className="w-3 h-3" />
                        {cfg.label}
                      </span>
                    </div>
                    <p className="text-xs text-gray-400">
                      {new Date(order.created_at).toLocaleDateString("en-US", {
                        weekday: "long",
                        year: "numeric",
                        month: "long",
                        day: "numeric",
                      })}
                    </p>
                    <p className="truncate text-xs text-gray-500 mt-0.5">
                      {order.items.map((item) => item.product_name).join(", ")}
                    </p>
                    <p className="text-xs text-gray-400 mt-0.5">
                      {order.items.length} item
                      {order.items.length !== 1 ? "s" : ""}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {groupFulfillmentsByStore(order.fulfillments).map((fulfillment) => {
                        const fulfillmentConfig =
                          STATUS_CONFIG[fulfillment.status] ?? STATUS_CONFIG.pending;
                        return (
                          <span
                            key={fulfillment.id}
                            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${fulfillmentConfig.color}`}
                          >
                            {fulfillment.vendor_name}: {fulfillmentConfig.label}
                          </span>
                        );
                      })}
                    </div>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="font-bold text-gray-900 dark:text-white">
                      ${parseFloat(order.total_amount).toFixed(2)}
                    </p>
                    <p className="text-xs text-orange-500 mt-1">
                      View details →
                    </p>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
