export function newCheckoutIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `checkout-${crypto.randomUUID()}`;
  }
  const random = Math.random().toString(36).slice(2);
  return `checkout-${Date.now().toString(36)}-${random}`;
}
