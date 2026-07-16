"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, LoaderCircle } from "lucide-react";

type PayPalApprovalData = { orderID: string };

type PayPalField = {
  render: (selector: string) => Promise<void>;
};

type PayPalCardFieldsInstance = {
  isEligible: () => boolean;
  NameField: () => PayPalField;
  NumberField: () => PayPalField;
  ExpiryField: () => PayPalField;
  CVVField: () => PayPalField;
  submit: () => Promise<void>;
};

type PayPalNamespace = {
  CardFields: (options: {
    createOrder: () => Promise<string>;
    onApprove: (data: PayPalApprovalData) => Promise<void>;
    onError: (error: unknown) => void;
    style?: Record<string, Record<string, string>>;
  }) => PayPalCardFieldsInstance;
};

declare global {
  interface Window {
    paypal?: PayPalNamespace;
  }
}

let paypalScriptPromise: Promise<void> | null = null;

function loadPayPalScript(clientId: string, clientToken: string): Promise<void> {
  if (window.paypal?.CardFields) return Promise.resolve();
  if (paypalScriptPromise) return paypalScriptPromise;

  const promise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      "script[data-phsarkhmer-paypal-card-fields]",
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => reject(new Error("Could not load PayPal card fields.")),
        { once: true },
      );
      return;
    }

    const query = new URLSearchParams({
      "client-id": clientId,
      components: "card-fields",
      currency: "USD",
      intent: "capture",
    });
    const script = document.createElement("script");
    script.src = `https://www.paypal.com/sdk/js?${query.toString()}`;
    script.async = true;
    script.dataset.clientToken = clientToken;
    script.dataset.phsarkhmerPaypalCardFields = "true";
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Could not load PayPal card fields."));
    document.head.appendChild(script);
  }).catch((error: unknown) => {
    paypalScriptPromise = null;
    throw error;
  });

  paypalScriptPromise = promise;
  return promise;
}

interface PayPalCardFieldsProps {
  paypalOrderId: string;
  clientToken: string;
  onApprove: (paypalOrderId: string) => Promise<void>;
  onError: (message: string) => void;
}

export function PayPalCardFields({
  paypalOrderId,
  clientToken,
  onApprove,
  onError,
}: PayPalCardFieldsProps) {
  const clientId = process.env.NEXT_PUBLIC_PAYPAL_CLIENT_ID ?? "";
  const cardFieldsRef = useRef<PayPalCardFieldsInstance | null>(null);
  const initializedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [eligible, setEligible] = useState(true);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!clientId || !clientToken || initializedRef.current) {
      setLoading(false);
      return;
    }

    let active = true;
    initializedRef.current = true;

    void loadPayPalScript(clientId, clientToken)
      .then(async () => {
        if (!active || !window.paypal?.CardFields) return;
        const instance = window.paypal.CardFields({
          createOrder: async () => paypalOrderId,
          onApprove: async (data) => onApprove(data.orderID),
          onError: (reason) => {
            const message =
              reason instanceof Error
                ? reason.message
                : "PayPal could not process the card payment.";
            setError(message);
            onError(message);
          },
          style: {
            input: {
              "font-size": "16px",
              color: "#111827",
            },
            ".invalid": { color: "#dc2626" },
          },
        });

        if (!instance.isEligible()) {
          setEligible(false);
          return;
        }

        cardFieldsRef.current = instance;
        await Promise.all([
          instance.NameField().render("#paypal-card-name"),
          instance.NumberField().render("#paypal-card-number"),
          instance.ExpiryField().render("#paypal-card-expiry"),
          instance.CVVField().render("#paypal-card-cvv"),
        ]);
        if (active) setReady(true);
      })
      .catch((reason: unknown) => {
        const message =
          reason instanceof Error
            ? reason.message
            : "Could not initialize PayPal card fields.";
        setError(message);
        onError(message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [clientId, clientToken, onApprove, onError, paypalOrderId]);

  async function submit() {
    if (!cardFieldsRef.current) return;
    setSubmitting(true);
    setError(null);
    try {
      await cardFieldsRef.current.submit();
    } catch (reason) {
      const message =
        reason instanceof Error
          ? reason.message
          : "Please check the card details and try again.";
      setError(message);
      onError(message);
    } finally {
      setSubmitting(false);
    }
  }

  if (!clientId || !clientToken) {
    return (
      <PaymentError>
        PayPal card entry is not configured. Add
        {" "}
        <code>NEXT_PUBLIC_PAYPAL_CLIENT_ID</code> to the frontend environment and
        confirm that the backend can generate a PayPal client token.
      </PaymentError>
    );
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 py-10 text-sm text-gray-500">
        <LoaderCircle className="h-5 w-5 animate-spin" /> Loading secure PayPal
        card fields…
      </div>
    );
  }

  if (!eligible) {
    return (
      <PaymentError>
        PayPal Advanced Credit and Debit Card Payments is not enabled or is not
        eligible for this merchant account. Enable it in the PayPal Developer
        Dashboard before using direct card entry.
      </PaymentError>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <label className="mb-1.5 block text-xs font-semibold text-gray-700 dark:text-gray-300">
          Name on card
        </label>
        <div id="paypal-card-name" className="h-12 rounded-xl border border-gray-200 bg-white px-3 py-3 dark:border-gray-700" />
      </div>
      <div>
        <label className="mb-1.5 block text-xs font-semibold text-gray-700 dark:text-gray-300">
          Card number
        </label>
        <div id="paypal-card-number" className="h-12 rounded-xl border border-gray-200 bg-white px-3 py-3 dark:border-gray-700" />
      </div>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="mb-1.5 block text-xs font-semibold text-gray-700 dark:text-gray-300">
            Expiry
          </label>
          <div id="paypal-card-expiry" className="h-12 rounded-xl border border-gray-200 bg-white px-3 py-3 dark:border-gray-700" />
        </div>
        <div>
          <label className="mb-1.5 block text-xs font-semibold text-gray-700 dark:text-gray-300">
            Security code
          </label>
          <div id="paypal-card-cvv" className="h-12 rounded-xl border border-gray-200 bg-white px-3 py-3 dark:border-gray-700" />
        </div>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <button
        type="button"
        onClick={() => void submit()}
        disabled={submitting || !ready}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#0070ba] px-5 py-3 font-semibold text-white hover:bg-[#005ea6] disabled:opacity-60"
      >
        {submitting && <LoaderCircle className="h-4 w-4 animate-spin" />}
        {submitting ? "Processing card…" : "Pay with Credit / Debit Card"}
      </button>
    </div>
  );
}

function PaymentError({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <p>{children}</p>
      </div>
    </div>
  );
}
