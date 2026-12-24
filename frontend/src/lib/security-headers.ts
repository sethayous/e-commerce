/**
 * Browser security headers shared by the Next.js config and tests.
 *
 * The CSP is intentionally static (no per-request nonce) so App Router pages
 * keep static rendering. Inline React/Next hydration scripts and styles are
 * allowed, while all other resource classes are restricted to the site itself
 * plus the payment providers used by checkout (Stripe and PayPal) and the ABA
 * PayWay redirect form target.
 */

const PAYMENT_SCRIPT_ORIGINS = [
  "https://js.stripe.com",
  "https://*.stripe.com",
  "https://www.paypal.com",
  "https://*.paypal.com",
  "https://*.paypalobjects.com",
];

const PAYMENT_FRAME_ORIGINS = [
  "https://js.stripe.com",
  "https://hooks.stripe.com",
  "https://checkout.stripe.com",
  "https://*.stripe.com",
  "https://*.stripe.network",
  "https://www.paypal.com",
  "https://*.paypal.com",
  "https://*.paypalobjects.com",
];

const PAYMENT_CONNECT_ORIGINS = [
  "https://api.stripe.com",
  "https://*.stripe.com",
  "https://*.stripe.network",
  "https://www.paypal.com",
  "https://*.paypal.com",
  "https://*.paypalobjects.com",
];

const PAYMENT_FORM_ORIGINS = [
  "'self'",
  "https://checkout-sandbox.payway.com.kh",
  "https://checkout.payway.com.kh",
  "https://*.paypal.com",
  "https://*.stripe.com",
];

export interface SecurityHeader {
  key: string;
  value: string;
}

export function buildContentSecurityPolicy(isDev: boolean): string {
  const scriptSrc = [
    "'self'",
    "'unsafe-inline'",
    ...PAYMENT_SCRIPT_ORIGINS,
    ...(isDev ? ["'unsafe-eval'"] : []),
  ].join(" ");

  const connectSrc = [
    "'self'",
    ...PAYMENT_CONNECT_ORIGINS,
    ...(isDev ? ["ws:", "wss:"] : []),
  ].join(" ");

  return [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline'",
    [
      "img-src",
      "'self'",
      "data:",
      "blob:",
      "https://*.amazonaws.com",
      "https://images.unsplash.com",
      "https://*.stripe.com",
      "https://*.stripe.network",
      "https://*.paypal.com",
      "https://*.paypalobjects.com",
    ].join(" "),
    "font-src 'self' data:",
    `connect-src ${connectSrc}`,
    `frame-src ${PAYMENT_FRAME_ORIGINS.join(" ")}`,
    "media-src 'self' blob: data:",
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    `form-action ${PAYMENT_FORM_ORIGINS.join(" ")}`,
    "frame-ancestors 'none'",
    ...(isDev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");
}

export function buildSecurityHeaders(isDev: boolean): SecurityHeader[] {
  return [
    {
      key: "Content-Security-Policy",
      value: buildContentSecurityPolicy(isDev),
    },
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "X-Frame-Options", value: "DENY" },
    {
      key: "Referrer-Policy",
      value: "strict-origin-when-cross-origin",
    },
    {
      key: "Permissions-Policy",
      value: "camera=(), microphone=(), geolocation=()",
    },
  ];
}
