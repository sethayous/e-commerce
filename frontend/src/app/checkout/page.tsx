"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import toast from "react-hot-toast";
import { Check, ChevronRight, CreditCard, MapPin, Package } from "lucide-react";
import { useCartStore } from "@/src/store/cart-store";
import { api } from "@/src/lib/api-client";

// ── Validation schema ─────────────────────────────────────────────────────────
const checkoutSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  address_line1: z.string().min(5, "Address is required"),
  address_line2: z.string().optional(),
  city: z.string().min(2, "City is required"),
  state: z.string().optional(),
  country: z.string().min(2, "Country is required"),
  postal_code: z
    .string()
    .regex(/^[0-9]{3,10}$/, "Postal code must be numbers only"),
  phone: z
    .string()
    .regex(/^[\d\s+()\-]{7,20}$/, "Phone must contain only numbers")
    .optional()
    .or(z.literal("")),
  coupon_code: z.string().optional(),
  notes: z.string().optional(),
  payment_provider: z.enum(["stripe", "paypal", "aba_payway", "cod"]),
});

type CheckoutForm = z.infer<typeof checkoutSchema>;

// ── Steps ─────────────────────────────────────────────────────────────────────
const STEPS = [
  { id: 1, label: "Address", icon: MapPin },
  { id: 2, label: "Payment", icon: CreditCard },
  { id: 3, label: "Review", icon: Package },
];

export default function CheckoutPage() {
  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [orderId, setOrderId] = useState<string | null>(null);

  const cart = useCartStore((s) => s.cart);
  const clearCart = useCartStore((s) => s.clearCart);
  const router = useRouter();

  const {
    register,
    handleSubmit,
    getValues,
    watch,
    formState: { errors },
  } = useForm<CheckoutForm>({
    resolver: zodResolver(checkoutSchema),
    defaultValues: { payment_provider: "stripe", country: "US" },
  });

  const paymentProvider = watch("payment_provider");

  const subtotal =
    cart?.items.reduce(
      (acc, i) => acc + parseFloat(i.unit_price) * i.quantity,
      0,
    ) ?? 0;
  const shipping = subtotal >= 50 ? 0 : 5.99;
  const tax = subtotal * 0.08;
  const total = subtotal + shipping + tax;

  async function onSubmit(data: CheckoutForm) {
    setIsSubmitting(true);
    try {
      // Use direct fetch with localStorage token to avoid api-client hydration race condition
      const BASE_URL =
        process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
      const token = localStorage.getItem("access_token") ?? "";
      if (!token) {
        toast.error("Please sign in to complete your order");
        router.push("/auth/login");
        return;
      }

      const payload = {
        shipping_address: {
          full_name: data.full_name,
          address_line1: data.address_line1,
          address_line2: data.address_line2,
          city: data.city,
          state: data.state,
          country: data.country,
          postal_code: data.postal_code,
          phone: data.phone,
        },
        coupon_code: data.coupon_code || undefined,
        notes: data.notes || undefined,
        payment_provider: data.payment_provider,
      };

      const res = await fetch(`${BASE_URL}/orders/checkout`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(
          errBody.error?.message ?? `Order failed (${res.status})`,
        );
      }

      const order = await res.json();
      setOrderId(order.id);
      await clearCart();
      toast.success("Order placed successfully!");
      router.push(`/dashboard/orders/${order.id}?success=true`);
    } catch (err: any) {
      toast.error(err.message ?? "Checkout failed. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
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
        <a
          href="/products"
          className="inline-flex items-center gap-2 bg-brand-500 text-white font-semibold px-6 py-3 rounded-xl hover:bg-brand-600 transition-colors"
        >
          Shop Now
        </a>
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <h1 className="font-display text-2xl font-bold text-gray-900 dark:text-white mb-8">
        Checkout
      </h1>

      {/* ── Step progress ────────────────────────────────────────── */}
      <div className="flex items-center mb-8">
        {STEPS.map((step, i) => (
          <div
            key={step.id}
            className="flex items-center flex-1 last:flex-none"
          >
            <button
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
                {step.id < currentStep ? (
                  <Check className="w-4 h-4" />
                ) : (
                  step.id
                )}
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
            {i < STEPS.length - 1 && (
              <div
                className={`h-px flex-1 mx-3 ${step.id < currentStep ? "bg-green-300" : "bg-gray-200 dark:bg-gray-700"}`}
              />
            )}
          </div>
        ))}
      </div>

      <form onSubmit={handleSubmit(onSubmit)}>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* ── Form column ─────────────────────────────────────── */}
          <div className="lg:col-span-2 space-y-6">
            {/* Step 1: Address */}
            {currentStep === 1 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <MapPin className="w-5 h-5 text-brand-500" /> Shipping Address
                </h2>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <FormField
                    label="Full Name *"
                    error={errors.full_name?.message}
                  >
                    <input
                      {...register("full_name")}
                      placeholder="Alice Smith"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField label="Phone">
                    <input
                      {...register("phone")}
                      placeholder="+1 555 000 0001"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField
                    label="Address Line 1 *"
                    className="sm:col-span-2"
                    error={errors.address_line1?.message}
                  >
                    <input
                      {...register("address_line1")}
                      placeholder="123 Main St"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField label="Address Line 2" className="sm:col-span-2">
                    <input
                      {...register("address_line2")}
                      placeholder="Apt 4B"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField label="City *" error={errors.city?.message}>
                    <input
                      {...register("city")}
                      placeholder="New York"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField label="State / Province">
                    <input
                      {...register("state")}
                      placeholder="NY"
                      className={inputCls}
                    />
                  </FormField>
                  <FormField label="Country *" error={errors.country?.message}>
                    <select {...register("country")} className={inputCls}>
                      <option value="US">United States</option>
                      <option value="KH">Cambodia</option>
                      <option value="GB">United Kingdom</option>
                      <option value="AU">Australia</option>
                      <option value="SG">Singapore</option>
                    </select>
                  </FormField>
                  <FormField
                    label="Postal Code *"
                    error={errors.postal_code?.message}
                  >
                    <input
                      {...register("postal_code")}
                      placeholder="10001"
                      className={inputCls}
                    />
                  </FormField>
                </div>

                <button
                  type="button"
                  onClick={() => setCurrentStep(2)}
                  className="w-full flex items-center justify-center gap-2 bg-brand-500 hover:bg-brand-600 text-white font-semibold py-3 px-6 rounded-xl transition-colors mt-2"
                >
                  Continue to Payment <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            )}

            {/* Step 2: Payment */}
            {currentStep === 2 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <CreditCard className="w-5 h-5 text-brand-500" /> Payment
                  Method
                </h2>

                <div className="grid grid-cols-2 gap-3">
                  {PAYMENT_METHODS.map(({ id, label, icon }) => (
                    <label
                      key={id}
                      className={`flex items-center gap-3 p-4 rounded-xl border cursor-pointer transition-all ${
                        watch("payment_provider") === id
                          ? "border-brand-500 bg-brand-50 dark:bg-brand-950"
                          : "border-gray-200 dark:border-gray-700 hover:border-gray-300"
                      }`}
                    >
                      <input
                        type="radio"
                        value={id}
                        {...register("payment_provider")}
                        className="sr-only"
                      />
                      <span className="text-xl">{icon}</span>
                      <span className="text-sm font-medium text-gray-800 dark:text-gray-200">
                        {label}
                      </span>
                    </label>
                  ))}
                </div>

                <FormField label="Coupon Code (optional)">
                  <input
                    {...register("coupon_code")}
                    placeholder="WELCOME10"
                    className={inputCls}
                  />
                </FormField>

                <FormField label="Order Notes (optional)">
                  <textarea
                    {...register("notes")}
                    rows={3}
                    placeholder="Any special instructions…"
                    className={`${inputCls} resize-none`}
                  />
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

            {/* Step 3: Review & Place Order */}
            {currentStep === 3 && (
              <div className="bg-white dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-6 space-y-4">
                <h2 className="font-semibold text-lg text-gray-900 dark:text-white flex items-center gap-2">
                  <Package className="w-5 h-5 text-brand-500" /> Review Your
                  Order
                </h2>
                <div className="space-y-3">
                  {cart.items.map((item) => (
                    <div key={item.id} className="flex justify-between text-sm">
                      <span className="text-gray-600 dark:text-gray-400">
                        Item × {item.quantity}
                      </span>
                      <span className="font-medium text-gray-900 dark:text-white">
                        $
                        {(parseFloat(item.unit_price) * item.quantity).toFixed(
                          2,
                        )}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="border-t border-gray-100 dark:border-gray-800 pt-3 space-y-1">
                  {[
                    ["Subtotal", subtotal],
                    ["Shipping", shipping],
                    ["Tax (8%)", tax],
                  ].map(([label, val]) => (
                    <div
                      key={String(label)}
                      className="flex justify-between text-sm text-gray-600 dark:text-gray-400"
                    >
                      <span>{label}</span>
                      <span>${Number(val).toFixed(2)}</span>
                    </div>
                  ))}
                  <div className="flex justify-between text-base font-bold text-gray-900 dark:text-white pt-1">
                    <span>Total</span>
                    <span>${total.toFixed(2)}</span>
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full flex items-center justify-center gap-2 bg-green-600 hover:bg-green-700 disabled:bg-green-400 text-white font-bold py-4 px-6 rounded-xl transition-colors text-base"
                >
                  {isSubmitting
                    ? "Processing…"
                    : `Place Order — $${total.toFixed(2)}`}
                </button>
                <p className="text-xs text-center text-gray-400">
                  By placing your order, you agree to our Terms of Service and
                  Privacy Policy.
                </p>
              </div>
            )}
          </div>

          {/* ── Order summary sidebar ────────────────────────────── */}
          <div className="space-y-4">
            <div className="bg-gray-50 dark:bg-gray-900 rounded-2xl border border-gray-100 dark:border-gray-800 p-5">
              <h3 className="font-semibold text-gray-900 dark:text-white mb-4">
                Order Summary
              </h3>
              <div className="space-y-3 text-sm">
                {cart.items.map((item) => (
                  <div key={item.id} className="flex justify-between">
                    <span className="text-gray-600 dark:text-gray-400 truncate pr-2">
                      Item × {item.quantity}
                    </span>
                    <span className="font-medium text-gray-900 dark:text-white shrink-0">
                      $
                      {(parseFloat(item.unit_price) * item.quantity).toFixed(2)}
                    </span>
                  </div>
                ))}
                <div className="border-t border-gray-200 dark:border-gray-700 pt-3 space-y-1">
                  <div className="flex justify-between text-gray-500 dark:text-gray-400">
                    <span>Shipping</span>
                    <span>
                      {shipping === 0 ? "Free" : `$${shipping.toFixed(2)}`}
                    </span>
                  </div>
                  <div className="flex justify-between text-gray-500 dark:text-gray-400">
                    <span>Tax</span>
                    <span>${tax.toFixed(2)}</span>
                  </div>
                  <div className="flex justify-between font-bold text-gray-900 dark:text-white text-base pt-1">
                    <span>Total</span>
                    <span>${total.toFixed(2)}</span>
                  </div>
                </div>
              </div>
            </div>
            <div className="text-xs text-gray-400 dark:text-gray-500 text-center space-y-1">
              <p>🔒 SSL encrypted checkout</p>
              <p>💳 Stripe · PayPal · ABA PayWay · KHQR</p>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}

const inputCls =
  "w-full px-4 py-2.5 text-sm rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-all placeholder:text-gray-400";

const PAYMENT_METHODS = [
  { id: "stripe", label: "Credit Card", icon: "💳" },
  { id: "paypal", label: "PayPal", icon: "🅿️" },
  { id: "aba_payway", label: "ABA Pay", icon: "🏦" },
  { id: "cod", label: "Cash on Delivery", icon: "💵" },
];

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
