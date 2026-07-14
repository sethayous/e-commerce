# PhsarKhmer Frontend

Next.js 16 / React 19 frontend for the Smart E-Commerce platform. This version is aligned with the current FastAPI OpenAPI contract and the variant-based inventory, order, payment, analytics, recommendation, and administration APIs.

## Requirements

- Node.js 24 (matches `docker/Dockerfile.frontend`)
- npm
- Running FastAPI backend

## Environment

Copy the example file:

```powershell
Copy-Item .env.local.example .env.local
```

Development defaults:

```dotenv
API_URL=http://api:8000/api/v1
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
OPENAPI_URL=http://localhost:8000/openapi.json
```

`API_URL` is used by Next.js server components inside Docker. `NEXT_PUBLIC_API_URL` must be reachable by the browser on the host machine.

## Install and verify

```powershell
npm ci
npm run type-check
npm run lint
npm run test
npm run build
```

Or run the combined check:

```powershell
npm run check
```

## Docker

From the project root:

```powershell
docker compose up -d --build frontend
```

Then open `http://localhost:3000`.

## API contract generation

The generated contract is stored at `src/types/openapi.d.ts`.

With the backend running:

```powershell
npm run generate:api
npm run type-check
```

Commit both the backend change and regenerated type file together.

## Architecture

- `src/lib/api/` — one shared authenticated HTTP client and domain API modules
- `src/types/openapi.d.ts` — generated FastAPI contract
- `src/types/api.ts` — readable aliases and UI-specific refinements
- `src/store/` — Zustand authentication and cart state
- `src/hooks/` — React Query data and mutation hooks
- `src/components/features/` — catalog, cart, reviews, recommendations, and support UI
- `src/components/admin/` — platform, vendor, report, and ML model status UI
- `src/components/vendor/` — vendor dashboard UI
- `src/app/` — Next.js App Router pages

## Current payment support

The current end-to-end frontend flow exposes **Cash on Delivery**, because it is the backend gateway that works without an external browser SDK. Checkout now performs both operations:

1. Create and reserve the order through `/orders/checkout`
2. Register the COD payment through `/payments/process`

If payment registration fails, the frontend attempts to cancel the newly created order so inventory reservations are released.

Stripe requires a real Stripe Elements payment-method token UI. PayPal, ABA PayWay, and KHQR are present in the backend enum but their gateways currently return “not implemented,” so the frontend does not advertise them.

## ML recommendation integration

The UI supports:

- Personalized recommendations for signed-in users
- Similar-product recommendations on product pages
- Model readiness/version/source/metrics in the admin dashboard
- Product view, click, wishlist, add-to-cart, search, remove-from-cart, and purchase behavior events
- One purchase event per order item after successful checkout/payment

Recommendation responses contain product IDs. The frontend hydrates those IDs from catalog pages while preserving ranking order. A future backend batch endpoint such as `GET /products/by-ids` would make this more efficient for catalogs larger than 1,000 products.

## Chat support

The current chatbot backend persists conversation state but does not generate automated answers. The widget therefore presents itself as persistent shopping support rather than claiming live AI responses.
