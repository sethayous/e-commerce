"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, LoaderCircle } from "lucide-react";

type PayPalApprovalData = { orderID: string };
type PayPalFieldState = { isFormValid?: boolean };
type PayPalFieldOptions = {
  placeholder?: string;
  style?: Record<string, Record<string, string>>;
};
type PayPalField = {
  render: (target: HTMLElement | string) => Promise<void>;
  close?: () => void;
  focus?: () => void;
};
type PayPalCardFieldsInstance = {
  isEligible: () => boolean;
  NameField: (options?: PayPalFieldOptions) => PayPalField;
  NumberField: (options?: PayPalFieldOptions) => PayPalField;
  ExpiryField: (options?: PayPalFieldOptions) => PayPalField;
  CVVField: (options?: PayPalFieldOptions) => PayPalField;
  getState?: () => Promise<PayPalFieldState>;
  submit: () => Promise<void>;
};
type PayPalNamespace = {
  CardFields: (options: {
    createOrder: () => Promise<string>;
    onApprove: (data: PayPalApprovalData) => Promise<void>;
    onError: (error: unknown) => void;
    inputEvents?: {
      onChange?: (state: PayPalFieldState) => void;
      onFocus?: () => void;
      onBlur?: () => void;
    };
    style?: Record<string, Record<string, string>>;
  }) => PayPalCardFieldsInstance;
};

declare global {
  interface Window {
    paypal?: PayPalNamespace;
  }
}

let paypalScriptPromise: Promise<void> | null = null;
let paypalScriptKey = "";

function loadPayPalScript(clientId: string, clientToken: string): Promise<void> {
  const key = `${clientId}:${clientToken}`;
  const existing = document.querySelector<HTMLScriptElement>(
    "script[data-phsarkhmer-paypal-card-fields]",
  );

  if (window.paypal?.CardFields && existing?.dataset.paypalKey === key) {
    return Promise.resolve();
  }
  if (paypalScriptPromise && paypalScriptKey === key) return paypalScriptPromise;

  if (existing) existing.remove();
  if (window.paypal) delete window.paypal;
  paypalScriptPromise = null;
  paypalScriptKey = key;

  paypalScriptPromise = new Promise<void>((resolve, reject) => {
    const query = new URLSearchParams({
      "client-id": clientId,
      components: "card-fields",
      currency: "USD",
      intent: "capture",
      commit: "true",
    });
    const script = document.createElement("script");
    script.src = `https://www.paypal.com/sdk/js?${query.toString()}`;
    script.async = true;
    script.setAttribute("data-client-token", clientToken);
    script.setAttribute("data-page-type", "checkout");
    script.dataset.phsarkhmerPaypalCardFields = "true";
    script.dataset.paypalKey = key;
    script.onload = () => {
      if (window.paypal?.CardFields) resolve();
      else reject(new Error("PayPal loaded without the Card Fields component."));
    };
    script.onerror = () => reject(new Error("Could not load PayPal card fields."));
    document.head.appendChild(script);
  }).catch((error: unknown) => {
    paypalScriptPromise = null;
    paypalScriptKey = "";
    throw error;
  });

  return paypalScriptPromise;
}

interface PayPalCardFieldsProps {
  paypalOrderId: string;
  clientToken: string;
  onApprove: (paypalOrderId: string) => Promise<void>;
  onError: (message: string) => void;
}

const fieldStyle = {
  input: {
    "font-size": "16px",
    "font-family": "Arial, sans-serif",
    color: "#111827",
    padding: "12px",
    "line-height": "24px",
  },
  ".invalid": { color: "#dc2626" },
  ":focus": { color: "#111827" },
};

export function PayPalCardFields({
  paypalOrderId,
  clientToken,
  onApprove,
  onError,
}: PayPalCardFieldsProps) {
  const clientId = process.env.NEXT_PUBLIC_PAYPAL_CLIENT_ID ?? "";
  const cardFieldsRef = useRef<PayPalCardFieldsInstance | null>(null);
  const renderedFieldsRef = useRef<PayPalField[]>([]);
  const nameRef = useRef<HTMLDivElement>(null);
  const numberRef = useRef<HTMLDivElement>(null);
  const expiryRef = useRef<HTMLDivElement>(null);
  const cvvRef = useRef<HTMLDivElement>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [eligible, setEligible] = useState(true);
  const [ready, setReady] = useState(false);
  const [formValid, setFormValid] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!clientId || !clientToken) {
      setLoading(false);
      return;
    }

    let active = true;
    setLoading(true);
    setReady(false);
    setFormValid(false);
    setError(null);

    void loadPayPalScript(clientId, clientToken)
      .then(async () => {
        if (!active || !window.paypal?.CardFields) return;
        if (!nameRef.current || !numberRef.current || !expiryRef.current || !cvvRef.current) {
          throw new Error("PayPal card field containers are unavailable.");
        }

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
          inputEvents: {
            onChange: (state) => setFormValid(Boolean(state.isFormValid)),
          },
          style: fieldStyle,
        });

        if (!instance.isEligible()) {
          setEligible(false);
          return;
        }

        const fields = [
          instance.NameField({ placeholder: "Name on card", style: fieldStyle }),
          instance.NumberField({ placeholder: "Card number", style: fieldStyle }),
          instance.ExpiryField({ placeholder: "MM/YY", style: fieldStyle }),
          instance.CVVField({ placeholder: "CVV", style: fieldStyle }),
        ];
        renderedFieldsRef.current = fields;
        cardFieldsRef.current = instance;

        await Promise.all([
          fields[0].render(nameRef.current),
          fields[1].render(numberRef.current),
          fields[2].render(expiryRef.current),
          fields[3].render(cvvRef.current),
        ]);

        if (!active) return;
        setReady(true);
        fields[1].focus?.();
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
      for (const field of renderedFieldsRef.current) field.close?.();
      renderedFieldsRef.current = [];
      cardFieldsRef.current = null;
    };
  }, [clientId, clientToken, onApprove, onError, paypalOrderId]);

  async function submit() {
    if (!cardFieldsRef.current) return;
    setSubmitting(true);
    setError(null);
    try {
      const state = await cardFieldsRef.current.getState?.();
      if (state && !state.isFormValid) {
        throw new Error("Please complete all card fields with valid details.");
      }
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
        PayPal card entry is not configured. Add{" "}
        <code>NEXT_PUBLIC_PAYPAL_CLIENT_ID</code> to the frontend environment and
        confirm that the backend can generate a PayPal client token.
      </PaymentError>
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
      {loading && (
        <div className="flex items-center justify-center gap-2 py-3 text-sm text-gray-500">
          <LoaderCircle className="h-5 w-5 animate-spin" /> Loading secure PayPal
          card fields…
        </div>
      )}

      <PayPalField label="Name on card" fieldRef={nameRef} />
      <PayPalField label="Card number" fieldRef={numberRef} />
      <div className="grid grid-cols-2 gap-4">
        <PayPalField label="Expiry" fieldRef={expiryRef} />
        <PayPalField label="Security code" fieldRef={cvvRef} />
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}
      <button
        type="button"
        onClick={() => void submit()}
        disabled={submitting || !ready || !formValid}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#0070ba] px-5 py-3 font-semibold text-white hover:bg-[#005ea6] disabled:cursor-not-allowed disabled:opacity-60"
      >
        {submitting && <LoaderCircle className="h-4 w-4 animate-spin" />}
        {submitting ? "Processing card…" : "Pay with Credit / Debit Card"}
      </button>
      {ready && !formValid && (
        <p className="text-center text-xs text-gray-400">
          Enter valid details in every required field to continue.
        </p>
      )}
    </div>
  );
}

function PayPalField({
  label,
  fieldRef,
}: {
  label: string;
  fieldRef: React.RefObject<HTMLDivElement | null>;
}) {
  return (
    <div>
      <label className="mb-1.5 block text-xs font-semibold text-gray-700 dark:text-gray-300">
        {label}
      </label>
      <div
        ref={fieldRef}
        className="relative min-h-12 overflow-hidden rounded-xl border border-gray-200 bg-white transition-colors focus-within:border-[#0070ba] focus-within:ring-2 focus-within:ring-[#0070ba]/20 dark:border-gray-700 [&>iframe]:absolute [&>iframe]:inset-0 [&>iframe]:h-full [&>iframe]:w-full [&>iframe]:pointer-events-auto"
      />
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
