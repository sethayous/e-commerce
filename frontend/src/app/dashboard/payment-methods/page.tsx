"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Elements } from "@stripe/react-stripe-js";
import { loadStripe } from "@stripe/stripe-js";
import { useTheme } from "next-themes";
import { useRouter } from "next/navigation";
import {
  Check,
  CreditCard,
  Pencil,
  Plus,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import toast from "react-hot-toast";
import { SavedCardSetupForm } from "@/src/components/payments/saved-card-setup-form";
import { api } from "@/src/lib/api-client";
import {
  useHasHydrated,
  useIsAuthenticated,
} from "@/src/store/auth-store";
import type {
  PaymentMethodBillingAddress,
  SavedPaymentMethod,
} from "@/src/types/api";

const EMPTY_BILLING: PaymentMethodBillingAddress = {
  line1: "",
  line2: "",
  city: "",
  state: "",
  postal_code: "",
  country: "KH",
};

function brandLabel(brand: string): string {
  return brand.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export default function PaymentMethodsPage() {
  const router = useRouter();
  const isAuthenticated = useIsAuthenticated();
  const hasHydrated = useHasHydrated();
  const { resolvedTheme } = useTheme();
  const [methods, setMethods] = useState<SavedPaymentMethod[]>([]);
  const [loading, setLoading] = useState(true);
  const [adding, setAdding] = useState(false);
  const [clientSecret, setClientSecret] = useState<string | null>(null);
  const [editing, setEditing] = useState<SavedPaymentMethod | null>(null);
  const [editLabel, setEditLabel] = useState("");
  const [editName, setEditName] = useState("");
  const [billing, setBilling] = useState<PaymentMethodBillingAddress>(EMPTY_BILLING);
  const [savingEdit, setSavingEdit] = useState(false);
  const [handledRedirect, setHandledRedirect] = useState(false);

  const publishableKey = process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY ?? "";
  const stripePromise = useMemo(
    () => (publishableKey ? loadStripe(publishableKey) : null),
    [publishableKey],
  );

  const loadMethods = useCallback(async () => {
    const data = await api.users.paymentMethods();
    setMethods(data);
  }, []);

  useEffect(() => {
    if (!hasHydrated) return;
    if (!isAuthenticated) {
      router.replace("/auth/login?next=/dashboard/payment-methods");
      return;
    }
    void loadMethods()
      .catch((error: Error) => toast.error(error.message))
      .finally(() => setLoading(false));
  }, [hasHydrated, isAuthenticated, loadMethods, router]);

  useEffect(() => {
    if (!isAuthenticated || handledRedirect) return;
    const params = new URLSearchParams(window.location.search);
    const setupIntentId = params.get("setup_intent");
    const redirectStatus = params.get("redirect_status");
    if (!setupIntentId || redirectStatus !== "succeeded") {
      setHandledRedirect(true);
      return;
    }

    setHandledRedirect(true);
    const stored = window.sessionStorage.getItem("pending-saved-card");
    let pending: { label?: string; is_default?: boolean } = {};
    try {
      pending = stored ? JSON.parse(stored) : {};
    } catch {
      pending = {};
    }

    void api.users
      .syncPaymentMethod({
        setup_intent_id: setupIntentId,
        label: pending.label || "Payment card",
        is_default: Boolean(pending.is_default),
      })
      .then(async () => {
        window.sessionStorage.removeItem("pending-saved-card");
        toast.success("Payment method saved");
        await loadMethods();
        router.replace("/dashboard/payment-methods");
      })
      .catch((error: Error) => toast.error(error.message));
  }, [handledRedirect, isAuthenticated, loadMethods, router]);

  async function beginAdd() {
    if (!stripePromise) {
      toast.error("Stripe publishable key is not configured");
      return;
    }
    try {
      const response = await api.users.createPaymentMethodSetupIntent();
      setClientSecret(response.client_secret);
      setAdding(true);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not open card form",
      );
    }
  }

  function beginEdit(method: SavedPaymentMethod) {
    setEditing(method);
    setEditLabel(method.label);
    setEditName(method.cardholder_name ?? "");
    setBilling({ ...EMPTY_BILLING, ...(method.billing_address ?? {}) });
  }

  async function saveEdit() {
    if (!editing) return;
    setSavingEdit(true);
    try {
      const updated = await api.users.updatePaymentMethod(editing.id, {
        label: editLabel.trim() || "Payment card",
        cardholder_name: editName.trim() || null,
        billing_address: Object.fromEntries(
          Object.entries(billing).map(([key, value]) => [
            key,
            typeof value === "string" && value.trim() === "" ? null : value,
          ]),
        ),
      });
      setMethods((current) =>
        current.map((method) => (method.id === updated.id ? updated : method)),
      );
      setEditing(null);
      toast.success("Payment method updated");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not update payment method",
      );
    } finally {
      setSavingEdit(false);
    }
  }

  async function setDefault(paymentMethodId: string) {
    try {
      const updated = await api.users.setDefaultPaymentMethod(paymentMethodId);
      setMethods((current) =>
        current.map((method) => ({
          ...method,
          is_default: method.id === updated.id,
        })),
      );
      toast.success("Default payment method updated");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not set default");
    }
  }

  async function remove(paymentMethodId: string) {
    if (!window.confirm("Remove this saved payment method?")) return;
    try {
      await api.users.removePaymentMethod(paymentMethodId);
      await loadMethods();
      toast.success("Payment method removed");
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not remove payment method",
      );
    }
  }

  if (!hasHydrated || !isAuthenticated) return null;

  const inputClass =
    "w-full rounded-lg border border-gray-200 bg-white px-3 py-2.5 text-sm text-gray-900 outline-none focus:ring-2 focus:ring-orange-500 dark:border-gray-700 dark:bg-gray-950 dark:text-white";

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            Payment Methods
          </h1>
          <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
            Manage cards available during Credit / Debit Card checkout.
          </p>
        </div>
        {!adding && (
          <button
            type="button"
            onClick={() => void beginAdd()}
            className="inline-flex items-center gap-2 rounded-lg bg-orange-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-600"
          >
            <Plus className="h-4 w-4" /> Add payment method
          </button>
        )}
      </div>

      {adding && clientSecret && stripePromise && (
        <section className="mb-6 rounded-xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="font-semibold text-gray-900 dark:text-white">
                Save a new card
              </h2>
              <p className="text-sm text-gray-500 dark:text-gray-400">
                Stripe may request bank authentication before saving.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setAdding(false);
                setClientSecret(null);
              }}
              className="rounded-full p-2 text-gray-400 hover:bg-gray-100 hover:text-gray-700 dark:hover:bg-gray-800 dark:hover:text-white"
              aria-label="Close card form"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
          <Elements
            stripe={stripePromise}
            options={{
              clientSecret,
              appearance: { theme: resolvedTheme === "dark" ? "night" : "stripe" },
            }}
          >
            <SavedCardSetupForm
              onCancel={() => {
                setAdding(false);
                setClientSecret(null);
              }}
              onSaved={async () => {
                await loadMethods();
                setAdding(false);
                setClientSecret(null);
              }}
            />
          </Elements>
        </section>
      )}

      <div className="space-y-4">
        {loading &&
          Array.from({ length: 2 }).map((_, index) => (
            <div
              key={index}
              className="h-32 animate-pulse rounded-xl bg-gray-100 dark:bg-gray-800"
            />
          ))}

        {!loading && methods.length === 0 && !adding && (
          <div className="rounded-xl border border-dashed border-gray-200 p-12 text-center dark:border-gray-700">
            <CreditCard className="mx-auto h-12 w-12 text-gray-300 dark:text-gray-700" />
            <h2 className="mt-4 font-semibold text-gray-900 dark:text-white">
              No saved payment methods
            </h2>
            <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
              Save a card to make future checkout faster.
            </p>
          </div>
        )}

        {methods.map((method) => (
          <article
            key={method.id}
            className="rounded-xl border border-gray-100 bg-white p-5 dark:border-gray-800 dark:bg-gray-900"
          >
            {editing?.id === method.id ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h2 className="font-semibold text-gray-900 dark:text-white">
                    Edit {brandLabel(method.card_brand)} •••• {method.card_last4}
                  </h2>
                  <button
                    type="button"
                    onClick={() => setEditing(null)}
                    className="rounded-full p-2 text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
                    aria-label="Cancel editing"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <input
                    value={editLabel}
                    onChange={(event) => setEditLabel(event.target.value)}
                    placeholder="Card label"
                    className={inputClass}
                  />
                  <input
                    value={editName}
                    onChange={(event) => setEditName(event.target.value)}
                    placeholder="Cardholder name"
                    className={inputClass}
                  />
                  <input
                    value={billing.line1 ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({ ...current, line1: event.target.value }))
                    }
                    placeholder="Billing address line 1"
                    className={`${inputClass} sm:col-span-2`}
                  />
                  <input
                    value={billing.line2 ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({ ...current, line2: event.target.value }))
                    }
                    placeholder="Billing address line 2"
                    className={`${inputClass} sm:col-span-2`}
                  />
                  <input
                    value={billing.city ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({ ...current, city: event.target.value }))
                    }
                    placeholder="City"
                    className={inputClass}
                  />
                  <input
                    value={billing.state ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({ ...current, state: event.target.value }))
                    }
                    placeholder="State / Province"
                    className={inputClass}
                  />
                  <input
                    value={billing.postal_code ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({
                        ...current,
                        postal_code: event.target.value,
                      }))
                    }
                    placeholder="Postal code"
                    className={inputClass}
                  />
                  <input
                    maxLength={2}
                    value={billing.country ?? ""}
                    onChange={(event) =>
                      setBilling((current) => ({
                        ...current,
                        country: event.target.value.toUpperCase(),
                      }))
                    }
                    placeholder="Country code (KH)"
                    className={inputClass}
                  />
                </div>
                <p className="text-xs text-gray-500 dark:text-gray-400">
                  Card number and expiry cannot be edited. Add a replacement card,
                  then remove this one.
                </p>
                <button
                  type="button"
                  onClick={() => void saveEdit()}
                  disabled={savingEdit}
                  className="rounded-lg bg-orange-500 px-4 py-2 text-sm font-semibold text-white hover:bg-orange-600 disabled:opacity-50"
                >
                  {savingEdit ? "Saving…" : "Save changes"}
                </button>
              </div>
            ) : (
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="flex gap-4">
                  <div className="flex h-12 w-16 items-center justify-center rounded-lg bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-200">
                    <CreditCard className="h-6 w-6" />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-semibold text-gray-900 dark:text-white">
                        {method.label}
                      </h2>
                      {method.is_default && (
                        <span className="rounded-full bg-green-50 px-2 py-0.5 text-xs font-semibold text-green-700 dark:bg-green-900/20 dark:text-green-400">
                          Default
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-sm font-medium text-gray-700 dark:text-gray-300">
                      {brandLabel(method.card_brand)} •••• {method.card_last4}
                    </p>
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      Expires {String(method.exp_month).padStart(2, "0")}/{method.exp_year}
                      {method.cardholder_name ? ` · ${method.cardholder_name}` : ""}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  {!method.is_default && (
                    <button
                      type="button"
                      onClick={() => void setDefault(method.id)}
                      className="rounded-lg border border-gray-200 px-3 py-2 text-xs font-semibold text-gray-700 hover:text-green-600 dark:border-gray-700 dark:text-gray-300"
                    >
                      <Check className="mr-1 inline h-3.5 w-3.5" /> Set default
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => beginEdit(method)}
                    className="rounded-lg border border-gray-200 p-2 text-gray-500 hover:text-orange-600 dark:border-gray-700 dark:text-gray-400"
                    aria-label="Edit payment method"
                  >
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void remove(method.id)}
                    className="rounded-lg border border-gray-200 p-2 text-gray-400 hover:text-red-500 dark:border-gray-700"
                    aria-label="Remove payment method"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </article>
        ))}
      </div>

      <div className="mt-6 flex items-start gap-3 rounded-xl border border-blue-100 bg-blue-50 p-4 text-sm text-blue-800 dark:border-blue-900 dark:bg-blue-950/30 dark:text-blue-300">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" />
        <p>
          Saved cards are attached to your Stripe customer account. PhsarKhmer
          never receives the full card number or security code.
        </p>
      </div>
    </div>
  );
}
