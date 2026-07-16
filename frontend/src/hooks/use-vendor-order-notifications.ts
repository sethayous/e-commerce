"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import toast from "react-hot-toast";
import type { Order } from "@/src/types/vendor";

export function useVendorOrderNotifications(
  orders: Order[],
  enabled: boolean,
) {
  const knownOrderIds = useRef<Set<string> | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(
    "unsupported",
  );

  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    setPermission(Notification.permission);
  }, []);

  useEffect(() => {
    if (!enabled) return;
    const currentIds = new Set(orders.map((order) => order.id));
    if (knownOrderIds.current === null) {
      knownOrderIds.current = currentIds;
      return;
    }

    const newOrders = orders.filter(
      (order) => !knownOrderIds.current?.has(order.id),
    );
    for (const order of orders) knownOrderIds.current.add(order.id);

    if (newOrders.length === 0) return;
    setUnreadCount((count) => count + newOrders.length);
    const message =
      newOrders.length === 1
        ? `New order ${newOrders[0].order_number} received.`
        : `${newOrders.length} new orders received.`;
    toast.success(message, { duration: 7_000 });

    if (typeof window !== "undefined" && Notification.permission === "granted") {
      const latest = newOrders[0];
      new Notification("New PhsarKhmer order", {
        body:
          newOrders.length === 1
            ? `${latest.order_number} · ${latest.items.map((item) => item.product_name).join(", ")}`
            : message,
        tag: latest.id,
      });
    }
  }, [enabled, orders]);

  const enableNotifications = useCallback(async () => {
    if (typeof window === "undefined" || !("Notification" in window)) {
      toast.error("Browser notifications are not supported here.");
      return;
    }
    const result = await Notification.requestPermission();
    setPermission(result);
    if (result === "granted") toast.success("Order notifications enabled.");
    else toast.error("Browser notification permission was not granted.");
  }, []);

  const clearUnread = useCallback(() => setUnreadCount(0), []);

  return { unreadCount, permission, enableNotifications, clearUnread };
}
