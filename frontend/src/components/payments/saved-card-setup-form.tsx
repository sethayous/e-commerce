"use client";

import { FormEvent, useState } from "react";
import { PaymentElement, useElements, useStripe } from "@stripe/react-stripe-js";
import { LockKeyhole } from "lucide-react";
import toast from "react-hot-toast";
import { api } from "@/src/lib/api-client";

interface SavedCardSetupFormProps {
  onSaved: () => Promise<void> | void;
  onCancel: () => void;
}

export function SavedCardSetupForm({
  onSaved,
  onCancel,
}: SavedCardSetupFormProps) {
  const stripe = useStripe();
  const elements = useElements();
  const [label, setLabel] = useState("Personal card");
  const [makeDefault, setMakeDefault] = useState(false);
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!stripe || !elements) return;

    setSaving(true);
    try {
      const returnUrl = `${window.location.origin}/dashboard/payment-methods`;
      window.sessionStorage.setItem(
        "pending-saved-card",
        JSON.stringify({ label: label.trim(), is_default: makeDefault }),
      );

      const result = await stripe.confirmSetup({
        elements,
        confirmParams: { return_url: returnUrl },
        redirect: "if_required",
      });

      if (result.error) {
        throw new Error(result.error.message ?? "Could not save this card");
      }
      if (!result.setupIntent?.id) {
        throw new Error("Stripe did not return the completed card setup");
      }

      await api.users.syncPaymentMethod({
        setup_intent_id: result.setupIntent.id,
        label: label.trim() || "Payment card",
        is_default: makeDefault,
      });
      window.sessionStorage.removeItem("pending-saved-card");
      toast.success("Payment method saved");
      await onSaved();
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not save payment method",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">
        Card label
        <input
          required
          maxLength={50}
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          placeholder="Personal card"
          className="input-base mt-1"
        />
      </label>

      <div className="rounded-xl border border-gray-200 bg-white p-4 dark:border-gray-700 dark:bg-gray-950">
        <PaymentElement
          options={{
            layout: "tabs",
            fields: { billingDetails: "auto" },
          }}
        />
      </div>

      <label className="flex items-start gap-3 text-sm text-gray-600 dark:text-gray-400">
        <input
          type="checkbox"
          checked={makeDefault}
          onChange={(event) => setMakeDefault(event.target.checked)}
          className="mt-1 h-4 w-4 rounded border-gray-300 text-orange-500 focus:ring-orange-500"
        />
        Use this as my default payment method
      </label>

      <div className="flex items-start gap-2 rounded-lg bg-gray-50 p-3 text-xs text-gray-500 dark:bg-gray-800/70 dark:text-gray-400">
        <LockKeyhole className="mt-0.5 h-4 w-4 shrink-0" />
        <p>
          Card numbers and security codes are collected and stored by Stripe.
          PhsarKhmer stores only the card brand, last four digits, and Stripe
          reference.
        </p>
      </div>

      <div className="flex gap-3">
        <button
          type="button"
          onClick={onCancel}
          disabled={saving}
          className="flex-1 rounded-lg border border-gray-200 px-4 py-2.5 font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-50 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-gray-800"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={!stripe || !elements || saving}
          className="flex-1 rounded-lg bg-orange-500 px-4 py-2.5 font-semibold text-white hover:bg-orange-600 disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save payment method"}
        </button>
      </div>
    </form>
  );
}
