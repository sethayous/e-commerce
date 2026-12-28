"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import Image from "next/image";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import toast from "react-hot-toast";
import {
  Banknote,
  Check,
  ChevronRight,
  CreditCard,
  Landmark,
  MapPin,
  Package,
  QrCode,
  WalletCards,
} from "lucide-react";
import { useCartStore } from "@/src/store/cart-store";
import { useHasHydrated, useIsAuthenticated } from "@/src/store/auth-store";
import { api } from "@/src/lib/api-client";
import { resolveMediaUrl } from "@/src/lib/api/client";
import { newCheckoutIdempotencyKey } from "@/src/lib/checkout-idempotency";
import type {
  OrderResponse,
  PaymentAction,
  PaymentProvider,
  VendorQrPayment,
} from "@/src/types/api";
import { StripeEmbeddedCheckout } from "@/src/components/payments/stripe-embedded-checkout";
import { PayPalCardFields } from "@/src/components/payments/paypal-card-fields";

const checkoutSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  address_line1: z.string().min(5, "Address is required"),
  address_line2: z.string().optional(),
  city: z.string().min(2, "City is required"),
  state: z.string().optional(),
  country: z.string().min(2, "Country is required"),
  postal_code: z
    .string()
    .regex(/^[0-9A-Za-z\s-]{2,12}$/, "Enter a valid postal code"),
  phone: z
    .string()
    .regex(/^[\d\s+()\-]{7,20}$/, "Enter a valid phone number")
    .optional()
    .or(z.literal("")),
  coupon_code: z.string().optional(),
  notes: z.string().max(1000, "Notes are too long").optional(),
  payment_provider: z.enum(["stripe", "paypal", "aba_payway", "cod"]),
});

type CheckoutForm = z.infer<typeof checkoutSchema>;

type PendingOnlinePayment = {
  order: OrderResponse;
  provider: Extract<PaymentProvider, "stripe" | "paypal">;
  action: PaymentAction;
  providerPaymentId: string;
};

type PendingQrPayment = {
  order: OrderResponse;
  instructions: VendorQrPayment[];
};

const STEPS = [
  { id: 1, label: "Address", icon: MapPin },
  { id: 2, label: "Payment", icon: CreditCard },
  { id: 3, label: "Review", icon: Package },
];

const PAYMENT_METHODS = [
  {
    id: "stripe" as const,
    label: "Credit / Debit Card",
    description: "Secure card payment powered by Stripe",
    icon: CreditCard,
  },
  {
    id: "paypal" as const,
    label: "PayPal Card",
    description: "Enter a credit or debit card",
    icon: WalletCards,
  },
  {
    id: "aba_payway" as const,
    label: "KHQR",
    description: "Scan each store's KHQR code",
    icon: Landmark,
  },
  {
    id: "cod" as const,
    label: "Cash on Delivery",
    description: "Pay when the order arrives",
    icon: Banknote,
  },
];

function submitProviderForm(action: PaymentAction): void {
  if (!action.url || !action.fields) {
    throw new Error("The payment provider form is incomplete.");
  }

  const form = document.createElement("form");
  form.method = action.method;
  form.action = action.url;
  form.style.display = "none";

  for (const [name, value] of Object.entries(action.fields)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.appendChild(input);
  }

  document.body.appendChild(form);
  form.submit();
}

async function trackPurchase(order: OrderResponse): Promise<void> {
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
}

export default function CheckoutPage() {
  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [pendingPayment, setPendingPayment] =
    useState<PendingOnlinePayment | null>(null);
  const [pendingQrPayment, setPendingQrPayment] =
    useState<PendingQrPayment | null>(null);
  const [isMarkingQrPaid, setIsMarkingQrPaid] = useState(false);
  const checkoutIdempotencyKey = useRef<string | null>(null);

  const cart = useCartStore((state) => state.cart);
  const fetchCart = useCartStore((state) => state.fetchCart);
  const clearCartState = useCartStore((state) => state.clearCartState);
  const isAuthenticated = useIsAuthenticated();
  const hasHydrated = useHasHydrated();
  const router = useRouter();

  const {
    register,
    handleSubmit,
    watch,
    reset,
    trigger,
    formState: { errors },
  } = useForm<CheckoutForm>({
    resolver: zodResolver(checkoutSchema),
    defaultValues: { payment_provider: "cod", country: "KH" },
  });

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login?next=/checkout");
      return;
    }

    void fetchCart().catch(() => undefined);
    void api.users
      .addresses()
      .then((addresses) => {
        const address = addresses.find((item) => item.is_default);
        if (!address) return;
        reset({
          full_name: address.full_name,
          phone: address.phone,
          address_line1: address.address_line1,
          address_line2: address.address_line2 ?? "",
          city: address.city,
          state: address.state,
          country: address.country,
          postal_code: address.postal_code,
          coupon_code: "",
          notes: "",
          payment_provider: "cod",
        });
      })
      .catch(() => undefined);
  }, [fetchCart, hasHydrated, isAuthenticated, reset, router]);

  const subtotal = Number(cart?.subtotal ?? 0);
  const selectedCountry = watch("country");
  const selectedPayment = watch("payment_provider");
  const shipping = cart?.items.length
    ? selectedCountry === "US"
      ? 5.99
      : 15
    : 0;
  const taxRates: Record<string, number> = { US: 0.08, KH: 0.1, GB: 0.2 };
  const estimatedTax = subtotal * (taxRates[selectedCountry] ?? 0);
  const estimatedTotal = subtotal + shipping + estimatedTax;

  async function continueToPayment() {
    const valid = await trigger([
      "full_name",
      "phone",
      "address_line1",
      "address_line2",
      "city",
      "state",
      "country",
      "postal_code",
    ]);
    if (valid) setCurrentStep(2);
  }

  async function onSubmit(data: CheckoutForm) {
    setIsSubmitting(true);
    let createdOrder: OrderResponse | null = null;

    try {
      const shippingAddress = {
        full_name: data.full_name,
        address_line1: data.address_line1,
        city: data.city,
        country: data.country,
        postal_code: data.postal_code,
        ...(data.address_line2 ? { address_line2: data.address_line2 } : {}),
        ...(data.state ? { state: data.state } : {}),
        ...(data.phone ? { phone: data.phone } : {}),
      };

      const idempotencyKey =
        checkoutIdempotencyKey.current ?? newCheckoutIdempotencyKey();
      checkoutIdempotencyKey.current = idempotencyKey;

      createdOrder = await api.orders.checkout({
        shipping_address: shippingAddress,
        coupon_code: data.coupon_code || undefined,
        notes: data.notes || undefined,
        payment_provider: data.payment_provider,
        idempotency_key: idempotencyKey,
      });
      checkoutIdempotencyKey.current = null;

      const initiation = await api.payments.process({
        order_id: createdOrder.id,
        provider: data.payment_provider,
      });

      if (initiation.action.type === "embedded") {
        if (!initiation.action.client_secret) {
          throw new Error("Stripe did not return an embedded checkout secret.");
        }
        if (!initiation.payment.provider_payment_id) {
          throw new Error("Stripe did not return a payment reference.");
        }
        clearCartState();
        setPendingPayment({
          order: createdOrder,
          provider: "stripe",
          action: initiation.action,
          providerPaymentId: initiation.payment.provider_payment_id,
        });
        return;
      }

      if (initiation.action.type === "paypal_card") {
        if (!initiation.payment.provider_payment_id) {
          throw new Error("PayPal did not return an order reference.");
        }
        if (!initiation.action.client_token) {
          throw new Error("PayPal did not return a secure card-fields token.");
        }
        clearCartState();
        setPendingPayment({
          order: createdOrder,
          provider: "paypal",
          action: initiation.action,
          providerPaymentId: initiation.payment.provider_payment_id,
        });
        return;
      }

      if (initiation.action.type === "vendor_qr") {
        const instructions = initiation.action.vendor_qr_payments ?? [];
        if (instructions.length === 0) {
          throw new Error("No vendor ABA KHQR instructions were returned.");
        }
        clearCartState();
        setPendingQrPayment({ order: createdOrder, instructions });
        return;
      }

      if (initiation.action.type === "redirect") {
        if (!initiation.action.url) {
          throw new Error("The payment provider did not return a checkout URL.");
        }
        clearCartState();
        window.location.assign(initiation.action.url);
        return;
      }

      if (initiation.action.type === "form") {
        clearCartState();
        submitProviderForm(initiation.action);
        return;
      }

      await trackPurchase(createdOrder);
      clearCartState();
      toast.success("Order placed successfully!");
      router.push(`/dashboard/orders/${createdOrder.id}?success=true`);
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "Checkout failed. Please try again.";

      if (createdOrder) {
        // Do not automatically cancel an order after a provider request fails.
        // The provider may already have created a hosted checkout session even
        // when a later API response/serialization step fails. Keep the order
        // pending so the customer can review or cancel it explicitly.
        clearCartState();
        toast.error(`${message} Your order remains pending.`);
        router.push(`/dashboard/orders/${createdOrder.id}`);
        return;
      }

      toast.error(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  const completePayPalCardPayment = useCallback(
    async (paypalOrderId: string) => {
      if (!pendingPayment || pendingPayment.provider !== "paypal") return;
      setIsSubmitting(true);
      try {
        const payment = await api.payments.complete({
          order_id: pendingPayment.order.id,
          provider: "paypal",
          provider_payment_id: paypalOrderId,
        });
        if (payment.status !== "succeeded") {
          throw new Error("PayPal has not completed this card payment.");
        }
        await trackPurchase(pendingPayment.order);
        toast.success("Card payment completed successfully!");
        router.push(
          `/dashboard/orders/${pendingPayment.order.id}?success=true`,
        );
      } catch (error) {
        toast.error(
          error instanceof Error
            ? error.message
            : "PayPal card payment could not be completed.",
        );
      } finally {
        setIsSubmitting(false);
      }
    },
    [pendingPayment, router],
  );

  const handlePayPalError = useCallback((message: string) => {
    toast.error(message);
  }, []);

  if (!hasHydrated || !isAuthenticated) return null;

  if (pendingQrPayment) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-10">
        <div className="mb-6">
          <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">
            Order {pendingQrPayment.order.order_number}
          </p>
          <h1 className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">
            Pay each store with KHQR
          </h1>
          <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
            This single order contains products from multiple stores. Scan each
            store&apos;s KHQR and pay the exact amount shown. Each vendor confirms
            only their own payment and fulfillment.
          </p>
        </div>

        <div className="grid gap-5 md:grid-cols-2">
          {pendingQrPayment.instructions.map((instruction) => (
            <section
              key={instruction.fulfillment_id}
              className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm dark:border-gray-800 dark:bg-gray-900"
            >
              <div className="mb-4 flex items-center gap-3">
                <div className="rounded-xl bg-brand-50 p-2 text-brand-600 dark:bg-brand-900/20">
                  <QrCode className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="font-semibold text-gray-900 dark:text-white">
                    {instruction.vendor_name}
                  </h2>
                  <Link
                    href={`/stores/${instruction.vendor_username}`}
                    className="text-xs text-brand-600 hover:text-brand-700"
                  >
                    @{instruction.vendor_username}
                  </Link>
                </div>
              </div>
              <div className="relative mx-auto aspect-square w-full max-w-72 overflow-hidden rounded-xl border border-gray-200 bg-white p-3">
                <Image
                  src={resolveMediaUrl(instruction.qr_url)}
                  alt={`${instruction.vendor_name} ABA KHQR`}
                  fill
                  sizes="288px"
                  className="object-contain p-3"
                />
              </div>
              <div className="mt-4 rounded-xl bg-gray-50 p-4 text-center dark:bg-gray-800">
                <p className="text-xs font-medium uppercase tracking-wide text-gray-500">
                  Pay this store
                </p>
                <p className="mt-1 text-3xl font-bold text-gray-900 dark:text-white">
                  {instruction.currency} {Number(instruction.amount).toFixed(2)}
                </p>
              </div>
            </section>
          ))}
        </div>

        <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-800 dark:bg-amber-900/20 dark:text-amber-300">
          After paying, keep your ABA receipts. The order remains pending for
          each store until that vendor verifies the incoming payment.
        </div>
        <div className="mt-6 flex justify-end">
          <button
            type="button"
            disabled={isMarkingQrPaid}
            onClick={async () => {
              setIsMarkingQrPaid(true);
              try {
                await api.payments.markAbaSubmitted(pendingQrPayment.order.id);
                toast.success("Payment submission recorded. Each vendor will verify their own receipt.");
                router.push(`/dashboard/orders/${pendingQrPayment.order.id}`);
              } catch (error) {
                toast.error(
                  error instanceof Error
                    ? error.message
                    : "Could not record your ABA payment submission.",
                );
              } finally {
                setIsMarkingQrPaid(false);
              }
            }}
            className="rounded-xl bg-brand-500 px-5 py-3 text-sm font-semibold text-white hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isMarkingQrPaid ? "Recording…" : "I have completed the payments"}
          </button>
        </div>
      </div>
    );
  }

  if (pendingPayment) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <div className="mb-6">
          <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">
            Order {pendingPayment.order.order_number}
          </p>
          <h1 className="mt-1 text-2xl font-bold text-gray-900 dark:text-white">
            Complete your card payment
          </h1>
          <p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
            Your order is reserved and remains pending until the payment is
            verified. Card details are collected securely by the payment
            provider and never pass through PhsarKhmer.
          </p>
        </div>

        <div className="rounded-2xl border border-gray-100 bg-white p-4 shadow-sm dark:border-gray-800 dark:bg-gray-900 sm:p-6">
          {pendingPayment.provider === "stripe" ? (
            <StripeEmbeddedCheckout
              clientSecret={pendingPayment.action.client_secret ?? ""}
            />
          ) : (
            <PayPalCardFields
              paypalOrderId={pendingPayment.providerPaymentId}
              clientToken={pendingPayment.action.client_token ?? ""}
              onApprove={completePayPalCardPayment}
              onError={handlePayPalError}
            />
          )}
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-gray-400">
            Do not close this page while the payment is processing.
          </p>
          <Link
            href={`/dashboard/orders/${pendingPayment.order.id}`}
            className="text-sm font-semibold text-brand-600 hover:text-brand-700"
          >
            View pending order →
          </Link>
        </div>
      </div>
    );
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="max-w-2xl mx-auto px-4 py-20 text-center">
        <Package className="w-16 h-16 text-gray-300 mx-auto mb-4" />
        <h1 className="font-display text-2xl font-bold text-gray-900 dark:text-white mb-2">
          Your cart is empty
        </h1>
        <p className="text-gray-500 mb-6">
          Add some items before checking out.
        </p>
        <Link
          href="/products"
          className="inline-flex items-center gap-2 bg-brand-500 text-white font-semibold px-6 py-3 rounded-xl hover:bg-brand-600 transition-colors"
        >
          Shop Now
        </Link>
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <h1 className="font-display text-2xl font-bold text-gray-900 dark:text-white mb-8">
        Checkout
      </h1>

      <div className="flex items-center mb-8">
        {STEPS.map((step, index) => (
          <div key={step.id} className="flex items-center flex-1 last:flex-none">
            <button
              type="button"
              onClick={() => step.id < currentStep && setCurrentStep(step.id)}
              className={`flex items-center gap-2 ${step.id < currentStep ? "cursor-pointer" : "cursor-default"}`}
            >
              <div
                className={`w-9 h-9 rounded-full flex items-center justify-center text-sm font-bold transition-all ${
                  step.id < currentStep
                    ? "bg-green-500 text-white"
                    : step.id === currentStep
                      ? "bg-brand-500 text-white"
                      : "bg-gray-100 dark:bg-gray-800 text-gray-400"
                }`}
              >
                {step.id < currentStep ? <Check className="w-4 h-4" /> : step.id}
              </div>
              <span
                className={`text-sm font-medium hidden sm:block ${
                  step.id === currentStep
                    ? "text-gray-900 dark:text-white"
                    : "text-gray-400"
                }`}
              >
                {step.label}
              </span>
            </button>
            {index < STEPS.length - 1 && (
              <div
                className={`h-px flex-1 mx-3 ${step.id < currentStep ? "bg-green-300" : "bg-gray-200 dark:bg-gray-700"}`}
              />
            )}
          </div>
        ))}
      </div>

      <form onSubmit={handleSubmit(onSubmit)}>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          <div className="lg:col-span-2 space-y-6">
            {currentStep === 1 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <MapPin className="w-5 h-5 text-brand-500" /> Shipping Address
                </h2>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <FormField label="Full Name *" error={errors.full_name?.message}>
                    <input {...register("full_name")} placeholder="Sok Dara" className={inputCls} />
                  </FormField>
                  <FormField label="Phone" error={errors.phone?.message}>
                    <input {...register("phone")} placeholder="+855 12 345 678" className={inputCls} />
                  </FormField>
                  <FormField label="Address Line 1 *" className="sm:col-span-2" error={errors.address_line1?.message}>
                    <input {...register("address_line1")} placeholder="Street and house number" className={inputCls} />
                  </FormField>
                  <FormField label="Address Line 2" className="sm:col-span-2">
                    <input {...register("address_line2")} placeholder="Apartment, unit, or landmark" className={inputCls} />
                  </FormField>
                  <FormField label="City *" error={errors.city?.message}>
                    <input {...register("city")} placeholder="Phnom Penh" className={inputCls} />
                  </FormField>
                  <FormField label="State / Province">
                    <input {...register("state")} placeholder="Phnom Penh" className={inputCls} />
                  </FormField>
                  <FormField label="Country *" error={errors.country?.message}>
                    <select {...register("country")} className={inputCls}>
                      <option value="KH">Cambodia</option>
                      <option value="US">United States</option>
                      <option value="GB">United Kingdom</option>
                      <option value="AU">Australia</option>
                      <option value="SG">Singapore</option>
                    </select>
                  </FormField>
                  <FormField label="Postal Code *" error={errors.postal_code?.message}>
                    <input {...register("postal_code")} placeholder="12000" className={inputCls} />
                  </FormField>
                </div>

                <button
                  type="button"
                  onClick={() => void continueToPayment()}
                  className="w-full flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 text-white font-semibold py-3 px-6 rounded-xl transition-colors mt-2"
                >
                  Continue to Payment <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}

            {currentStep === 2 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <CreditCard className="w-5 h-5 text-brand-500" /> Payment Method
                </h2>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {PAYMENT_METHODS.map(({ id, label, description, icon: Icon }) => (
                    <label
                      key={id}
                      className={`flex items-center gap-3 p-4 rounded-xl border cursor-pointer transition-all ${
                        selectedPayment === id
                          ? "border-brand-500 bg-brand-50 dark:bg-brand-950"
                          : "border-gray-200 dark:border-gray-700 hover:border-gray-300"
                      }`}
                    >
                      <input type="radio" value={id} {...register("payment_provider")} className="sr-only" />
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white text-brand-600 shadow-sm dark:bg-gray-800">
                        <Icon className="h-5 w-5" />
                      </span>
                      <span>
                        <span className="block text-sm font-semibold text-gray-900 dark:text-white">{label}</span>
                        <span className="block text-xs text-gray-500 dark:text-gray-400">{description}</span>
                      </span>
                    </label>
                  ))}
                </div>

                {selectedPayment !== "cod" && (
                  <p className="rounded-xl bg-blue-50 px-4 py-3 text-xs text-blue-700 dark:bg-blue-900/20 dark:text-blue-300">
                    Credit / Debit Card and PayPal card fields open securely inside this checkout. KHQR shows each vendor’s uploaded code and exact allocated amount.
                  </p>
                )}

                <FormField label="Coupon Code (optional)">
                  <input {...register("coupon_code")} placeholder="WELCOME10" className={inputCls} />
                </FormField>

                <FormField label="Order Notes (optional)" error={errors.notes?.message}>
                  <textarea {...register("notes")} rows={3} placeholder="Any special instructions…" className={`${inputCls} resize-none`} />
                </FormField>

                <button
                  type="button"
                  onClick={() => setCurrentStep(3)}
                  className="w-full flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 text-white font-semibold py-3 px-6 rounded-xl transition-colors"
                >
                  Review Order <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}

            {currentStep === 3 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <Package className="w-5 h-5 text-brand-500" /> Review Your Order
                </h2>
                <div className="space-y-3">
                  {cart.items.map((item) => (
                    <div key={item.id} className="flex justify-between gap-4 text-sm">
                      <span className="min-w-0 text-gray-600 dark:text-gray-400">
                        <span className="block truncate font-medium text-gray-800 dark:text-gray-200">
                          {item.variant.product.name}
                        </span>
                        <span className="text-xs">{item.variant.name} × {item.quantity}</span>
                      </span>
                      <span className="font-medium text-gray-900 dark:text-white shrink-0">
                        ${Number(item.total_price).toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="border-t border-gray-100 dark:border-gray-800 pt-3 space-y-1">
                  {[
                    ["Subtotal", subtotal],
                    ["Estimated shipping", shipping],
                    ["Estimated tax", estimatedTax],
                  ].map(([label, value]) => (
                    <div key={String(label)} className="flex justify-between text-sm text-gray-600 dark:text-gray-400">
                      <span>{label}</span>
                      <span>${Number(value).toFixed(2)}</span>
                    </div>
                  ))}
                  <div className="flex justify-between text-base font-bold text-gray-900 dark:text-white pt-1">
                    <span>Estimated total</span>
                    <span>${estimatedTotal.toFixed(2)}</span>
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full flex items-center justify-center gap-2 bg-green-600 hover:bg-green-700 disabled:bg-green-400 text-white font-bold py-4 px-6 rounded-xl transition-colors text-base"
                >
                  {isSubmitting ? "Processing…" : selectedPayment === "cod"
                    ? "Place Order"
                    : selectedPayment === "aba_payway"
                      ? "Place Order & Show KHQR"
                      : "Continue to Secure Card Payment"}
                </button>
                <p className="text-xs text-center text-gray-400">
                  The backend calculates the final total, reserves inventory, and verifies online payments before confirming the order.
                </p>
              </div>
            )}
          </div>

          <div className="space-y-4">
            <div className="bg-gray-50 dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-5">
              <h3 className="font-semibold text-gray-900 dark:text-white mb-4">Order Summary</h3>
              <div className="space-y-3 text-sm">
                {cart.items.map((item) => (
                  <div key={item.id} className="flex justify-between gap-3">
                    <span className="text-gray-600 dark:text-gray-400 truncate">
                      {item.variant.product.name} × {item.quantity}
                    </span>
                    <span className="font-medium text-gray-900 dark:text-white shrink-0">
                      ${Number(item.total_price).toFixed(2)}
                    </span>
                  </div>
                ))}
                <div className="border-t border-gray-200 dark:border-gray-700 pt-3 space-y-1">
                  <div className="flex justify-between text-gray-500 dark:text-gray-400">
                    <span>Estimated shipping</span>
                    <span>${shipping.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between text-gray-500 dark:text-gray-400">
                    <span>Estimated tax</span>
                    <span>${estimatedTax.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between font-bold text-gray-900 dark:text-white text-base pt-1">
                    <span>Estimated total</span>
                    <span>${estimatedTotal.toFixed(2)}</span>
                  </div>
                </div>
              </div>
            </div>
            <div className="text-xs text-gray-400 dark:text-gray-500 text-center space-y-1">
              <p>🔒 Gateway secrets stay on the backend</p>
              <p>Credit / Debit Card, PayPal Card, KHQR, and Cash on Delivery</p>
              <p>Final totals are calculated securely by the backend.</p>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}

const inputCls =
  "w-full px-4 py-2.5 text-sm rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-all placeholder:text-gray-400";

function FormField({
  label,
  children,
  error,
  className = "",
}: {
  label: string;
  children: React.ReactNode;
  error?: string;
  className?: string;
}) {
  return (
    <div className={className}>
      <label className="block text-xs font-semibold text-gray-700 dark:text-gray-300 mb-1.5">
        {label}
      </label>
      {children}
      {error && <p className="text-xs text-red-500 mt-1">{error}</p>}
    </div>
  );
}
