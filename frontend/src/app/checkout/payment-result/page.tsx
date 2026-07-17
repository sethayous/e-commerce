"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  LoaderCircle,
  ShoppingBag,
  XCircle,
} from "lucide-react";
import { api } from "@/src/lib/api-client";
import { useHasHydrated, useIsAuthenticated } from "@/src/store/auth-store";
import { useCartStore } from "@/src/store/cart-store";
import type { OrderResponse, PaymentProvider } from "@/src/types/api";

type ResultState = "checking" | "success" | "pending" | "cancelled" | "error";

type ResultProvider = Extract<
  PaymentProvider,
  "stripe" | "paypal" | "aba_payway"
>;

function isResultProvider(value: string | null): value is ResultProvider {
  return value === "stripe" || value === "paypal" || value === "aba_payway";
}

const PROVIDER_LABELS: Record<ResultProvider, string> = {
  stripe: "Credit / Debit Card",
  paypal: "PayPal",
  aba_payway: "KHQR",
};

function delay(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

async function trackPurchaseOnce(order: OrderResponse): Promise<void> {
  const storageKey = `phsarkhmer-purchase-${order.id}`;
  if (window.sessionStorage.getItem(storageKey)) return;

  await Promise.allSettled(
    order.items.map((item) =>
      api.analytics.track(
        "purchase",
        item.product_id,
        {
          order_id: order.id,
          variant_id: item.variant_id,
          quantity: item.quantity,
          total_price: item.total_price,
        },
        true,
      ),
    ),
  );
  window.sessionStorage.setItem(storageKey, "1");
}

function PaymentResultContent() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const hasHydrated = useHasHydrated();
  const isAuthenticated = useIsAuthenticated();
  const clearCartState = useCartStore((state) => state.clearCartState);

  const [state, setState] = useState<ResultState>("checking");
  const [message, setMessage] = useState("Verifying your payment securely…");

  const provider = searchParams.get("provider");
  const orderId = searchParams.get("order_id");
  const cancelled = searchParams.get("cancelled") === "true";

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      const next = encodeURIComponent(
        `/checkout/payment-result?${searchParams.toString()}`,
      );
      router.replace(`/auth/login?next=${next}`);
      return;
    }

    if (!isResultProvider(provider) || !orderId) {
      setState("error");
      setMessage("The payment return link is incomplete or invalid.");
      return;
    }

    const verifiedProvider = provider;
    const verifiedOrderId = orderId;

    clearCartState();

    if (cancelled) {
      setState("checking");
      setMessage("Cancelling the unpaid order and releasing its reserved stock…");
      void api.orders
        .cancel(verifiedOrderId)
        .then(() => {
          setState("cancelled");
          setMessage(
            "The provider checkout and unpaid order were cancelled. Reserved stock has been released.",
          );
        })
        .catch((error: unknown) => {
          setState("cancelled");
          setMessage(
            error instanceof Error
              ? `The provider checkout was cancelled. ${error.message}`
              : "The provider checkout was cancelled. Review the order status from your account.",
          );
        });
      return;
    }

    let active = true;

    async function verifyPayment() {
      const providerPaymentId =
        verifiedProvider === "stripe"
          ? searchParams.get("session_id") || undefined
          : verifiedProvider === "paypal"
            ? searchParams.get("token") || undefined
            : undefined;

      if ((verifiedProvider === "stripe" || verifiedProvider === "paypal") && !providerPaymentId) {
        if (active) {
          setState("error");
          setMessage(`${PROVIDER_LABELS[verifiedProvider]} did not return a payment reference.`);
        }
        return;
      }

      // ABA may redirect before its callback reaches the API, so allow a few
      // verification attempts. Stripe and PayPal usually settle immediately.
      const maxAttempts = verifiedProvider === "aba_payway" ? 6 : 2;

      for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
        try {
          const payment = await api.payments.complete({
            order_id: verifiedOrderId,
            provider: verifiedProvider,
            provider_payment_id: providerPaymentId,
          });

          if (payment.status === "succeeded") {
            const order = await api.orders.get(verifiedOrderId);
            await trackPurchaseOnce(order);
            if (!active) return;
            setState("success");
            setMessage(
              `Your ${PROVIDER_LABELS[verifiedProvider]} payment was verified and the order is confirmed.`,
            );
            return;
          }

          if (payment.status === "failed") {
            if (!active) return;
            setState("error");
            setMessage(
              `${PROVIDER_LABELS[verifiedProvider]} did not approve this payment. The order was not confirmed.`,
            );
            return;
          }
        } catch (error) {
          if (attempt === maxAttempts) {
            if (!active) return;
            setState("error");
            setMessage(
              error instanceof Error
                ? error.message
                : "The payment could not be verified.",
            );
            return;
          }
        }

        if (attempt < maxAttempts) await delay(2000);
      }

      if (active) {
        setState("pending");
        setMessage(
          `Your ${PROVIDER_LABELS[verifiedProvider]} payment is still being verified. You can safely check the order again from your account.`,
        );
      }
    }

    void verifyPayment();
    return () => {
      active = false;
    };
  }, [
    cancelled,
    clearCartState,
    hasHydrated,
    isAuthenticated,
    orderId,
    provider,
    router,
    searchParams,
  ]);

  const content = {
    checking: {
      icon: <LoaderCircle className="h-14 w-14 animate-spin text-brand-500" />,
      title: "Checking payment",
      panel: "border-blue-200 bg-blue-50 dark:border-blue-900 dark:bg-blue-950/30",
    },
    success: {
      icon: <CheckCircle2 className="h-14 w-14 text-green-500" />,
      title: "Payment successful",
      panel: "border-green-200 bg-green-50 dark:border-green-900 dark:bg-green-950/30",
    },
    pending: {
      icon: <Clock3 className="h-14 w-14 text-amber-500" />,
      title: "Payment pending",
      panel: "border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/30",
    },
    cancelled: {
      icon: <XCircle className="h-14 w-14 text-gray-500" />,
      title: "Checkout cancelled",
      panel: "border-gray-200 bg-gray-50 dark:border-gray-800 dark:bg-gray-900",
    },
    error: {
      icon: <AlertTriangle className="h-14 w-14 text-red-500" />,
      title: "Payment not confirmed",
      panel: "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/30",
    },
  }[state];

  if (!hasHydrated || !isAuthenticated) {
    return (
      <div className="flex min-h-[55vh] items-center justify-center">
        <LoaderCircle className="h-9 w-9 animate-spin text-brand-500" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-16">
      <div className={`rounded-2xl border p-8 text-center ${content.panel}`}>
        <div className="mb-5 flex justify-center">{content.icon}</div>
        <h1 className="font-display text-2xl font-bold text-gray-900 dark:text-white">
          {content.title}
        </h1>
        <p className="mx-auto mt-3 max-w-lg text-sm leading-6 text-gray-600 dark:text-gray-300">
          {message}
        </p>

        {orderId && state !== "checking" && (
          <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
            <Link
              href={`/dashboard/orders/${orderId}${state === "success" ? "?success=true" : ""}`}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-brand-500 px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-brand-600"
            >
              <ShoppingBag className="h-4 w-4" /> View Order
            </Link>
            <Link
              href="/products"
              className="inline-flex items-center justify-center rounded-xl border border-gray-200 bg-white px-5 py-3 text-sm font-semibold text-gray-700 transition-colors hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-200 dark:hover:bg-gray-800"
            >
              Continue Shopping
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}

export default function PaymentResultPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-[55vh] items-center justify-center">
          <LoaderCircle className="h-9 w-9 animate-spin text-brand-500" />
        </div>
      }
    >
      <PaymentResultContent />
    </Suspense>
  );
}
