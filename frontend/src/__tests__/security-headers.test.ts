import { describe, expect, it } from "vitest";
import {
  buildContentSecurityPolicy,
  buildSecurityHeaders,
} from "@/src/lib/security-headers";

function directive(csp: string, name: string): string {
  const match = csp
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${name} `));
  return match ?? "";
}

describe("browser security headers", () => {
  it("sets baseline browser protections", () => {
    const headers = Object.fromEntries(
      buildSecurityHeaders(false).map(({ key, value }) => [key, value]),
    );

    expect(headers["X-Content-Type-Options"]).toBe("nosniff");
    expect(headers["X-Frame-Options"]).toBe("DENY");
    expect(headers["Referrer-Policy"]).toBe("strict-origin-when-cross-origin");
    expect(headers["Permissions-Policy"]).toBe(
      "camera=(), microphone=(), geolocation=()",
    );
  });

  it("locks down CSP defaults while allowing payment providers", () => {
    const csp = buildContentSecurityPolicy(false);

    expect(directive(csp, "default-src")).toBe("default-src 'self'");
    expect(directive(csp, "object-src")).toBe("object-src 'none'");
    expect(directive(csp, "base-uri")).toBe("base-uri 'self'");
    expect(directive(csp, "frame-ancestors")).toBe("frame-ancestors 'none'");
    expect(csp).toContain("upgrade-insecure-requests");

    expect(directive(csp, "script-src")).toContain("https://js.stripe.com");
    expect(directive(csp, "script-src")).toContain("https://*.paypal.com");
    expect(directive(csp, "script-src")).not.toContain("'unsafe-eval'");
    expect(directive(csp, "frame-src")).toContain(
      "https://checkout.stripe.com",
    );
    expect(directive(csp, "frame-src")).toContain("https://*.paypal.com");
    expect(directive(csp, "form-action")).toContain(
      "https://checkout-sandbox.payway.com.kh",
    );
    expect(directive(csp, "form-action")).toContain(
      "https://checkout.payway.com.kh",
    );
    expect(directive(csp, "connect-src")).toContain("https://api.stripe.com");
  });

  it("allows development eval and websockets without weakening production", () => {
    const devCsp = buildContentSecurityPolicy(true);

    expect(directive(devCsp, "script-src")).toContain("'unsafe-eval'");
    expect(directive(devCsp, "connect-src")).toContain("ws:");
    expect(devCsp).not.toContain("upgrade-insecure-requests");
  });
});
