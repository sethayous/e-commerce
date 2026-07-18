import type {
  OrderFulfillment,
  OrderItem,
  OrderStatus,
  PaymentStatus,
} from "@/src/types/api";

const ACTIVE_STATUS_RANK: Partial<Record<OrderStatus, number>> = {
  pending: 0,
  confirmed: 1,
  processing: 2,
  shipped: 3,
  delivered: 4,
};

const PAYMENT_STATUS_RANK: Partial<Record<PaymentStatus, number>> = {
  pending: 0,
  processing: 1,
  succeeded: 2,
};

function aggregateOrderStatus(statuses: OrderStatus[]): OrderStatus {
  if (statuses.every((status) => status === "cancelled")) return "cancelled";
  if (statuses.every((status) => status === "refunded")) return "refunded";

  const active = statuses.filter((status) => status in ACTIVE_STATUS_RANK);
  if (active.length === 0) return statuses[0] ?? "pending";

  return active.reduce((leastAdvanced, status) =>
    (ACTIVE_STATUS_RANK[status] ?? 0) <
    (ACTIVE_STATUS_RANK[leastAdvanced] ?? 0)
      ? status
      : leastAdvanced,
  );
}

function aggregatePaymentStatus(statuses: PaymentStatus[]): PaymentStatus {
  if (statuses.every((status) => status === "succeeded")) return "succeeded";
  if (statuses.every((status) => status === "refunded")) return "refunded";
  if (statuses.every((status) => status === "partially_refunded")) {
    return "partially_refunded";
  }
  if (statuses.every((status) => status === "failed")) return "failed";

  const active = statuses.filter((status) => status in PAYMENT_STATUS_RANK);
  if (active.length === 0) return statuses[0] ?? "pending";

  return active.reduce((leastAdvanced, status) =>
    (PAYMENT_STATUS_RANK[status] ?? 0) <
    (PAYMENT_STATUS_RANK[leastAdvanced] ?? 0)
      ? status
      : leastAdvanced,
  );
}

function mergeItems(existing: OrderItem[], incoming: OrderItem[]): OrderItem[] {
  const byId = new Map(existing.map((item) => [item.id, item]));
  for (const item of incoming) byId.set(item.id, item);
  return [...byId.values()];
}

/**
 * Returns exactly one customer-facing fulfillment per store.
 *
 * The database enforces this invariant for new orders. The grouping remains as a
 * defensive layer for legacy orders created before store fulfillments were added.
 */
export function groupFulfillmentsByStore(
  fulfillments: OrderFulfillment[],
): OrderFulfillment[] {
  const stores = new Map<
    string,
    {
      fulfillment: OrderFulfillment;
      fulfillmentIds: Set<string>;
      statuses: OrderStatus[];
      paymentStatuses: PaymentStatus[];
    }
  >();

  for (const source of fulfillments) {
    const current = stores.get(source.vendor_id);
    if (!current) {
      stores.set(source.vendor_id, {
        fulfillment: {
          ...source,
          items: mergeItems([], source.items),
        },
        fulfillmentIds: new Set([source.id]),
        statuses: [source.status],
        paymentStatuses: [source.payment_status],
      });
      continue;
    }

    current.fulfillment.items = mergeItems(
      current.fulfillment.items,
      source.items,
    );

    // A repeated serialization of the same fulfillment must not double totals.
    if (!current.fulfillmentIds.has(source.id)) {
      current.fulfillmentIds.add(source.id);
      current.fulfillment.subtotal = String(
        Number(current.fulfillment.subtotal) + Number(source.subtotal),
      );
      current.fulfillment.shipping_amount = String(
        Number(current.fulfillment.shipping_amount) +
          Number(source.shipping_amount),
      );
      current.fulfillment.total_amount = String(
        Number(current.fulfillment.total_amount) + Number(source.total_amount),
      );
      current.statuses.push(source.status);
      current.paymentStatuses.push(source.payment_status);
    }

    current.fulfillment.payment_submitted_at ??=
      source.payment_submitted_at ?? null;
    current.fulfillment.payment_confirmed_at ??=
      source.payment_confirmed_at ?? null;
  }

  return [...stores.values()].map(
    ({ fulfillment, statuses, paymentStatuses }) => ({
      ...fulfillment,
      status: aggregateOrderStatus(statuses),
      payment_status: aggregatePaymentStatus(paymentStatuses),
    }),
  );
}
