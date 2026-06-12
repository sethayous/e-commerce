# Smart E-Commerce Platform — Architecture & Developer Guide

> **Stack**: FastAPI · PostgreSQL · Redis · Celery/RabbitMQ · Elasticsearch · Next.js · TypeScript · TailwindCSS  
> **Version**: 1.0.0 | **Environment**: Python 3.12 · Node.js 20

---

## Table of Contents

1. [System Architecture Overview](#1-system-architecture-overview)
2. [Backend Architecture](#2-backend-architecture)
3. [Database Schema](#3-database-schema)
4. [API Reference](#4-api-reference)
5. [Recommendation Engine](#5-recommendation-engine)
6. [Payment System](#6-payment-system)
7. [Frontend Architecture](#7-frontend-architecture)
8. [DevOps & Infrastructure](#8-devops--infrastructure)
9. [Security Model](#9-security-model)
10. [Testing Strategy](#10-testing-strategy)
11. [Development Roadmap](#11-development-roadmap)
12. [Getting Started](#12-getting-started)

---

## 1. System Architecture Overview

```
                     ┌─────────────────────────────────────────────────┐
                     │              CLIENT LAYER                        │
                     │   Next.js 15 · TypeScript · TailwindCSS          │
                     │   Zustand · React Query · Framer Motion           │
                     └────────────────────┬────────────────────────────┘
                                          │ HTTPS / WSS
                     ┌────────────────────▼────────────────────────────┐
                     │              NGINX (Reverse Proxy)               │
                     │   Rate limiting · SSL termination · Load balance │
                     └────────────┬──────────────────────┬─────────────┘
                                  │                      │
                     ┌────────────▼──────────┐  ┌───────▼────────────┐
                     │   FastAPI (3 pods)     │  │   Static Assets    │
                     │   Async · Uvicorn      │  │   CDN / S3         │
                     │   Pydantic v2          │  └────────────────────┘
                     └────────────┬──────────┘
                                  │
              ┌───────────────────┼──────────────────────┐
              │                   │                      │
   ┌──────────▼──────┐  ┌────────▼────────┐  ┌─────────▼────────┐
   │  PostgreSQL 16   │  │   Redis 7        │  │  Elasticsearch 8  │
   │  Primary DB      │  │  Cache + Sessions│  │  Product Search   │
   │  Read replicas   │  │  Celery results  │  │  Full-text        │
   └─────────────────┘  └────────┬────────┘  └──────────────────┘
                                  │
                         ┌────────▼────────┐
                         │   RabbitMQ 3    │
                         │   Message Broker │
                         └────────┬────────┘
                                  │
              ┌───────────────────┼──────────────────────┐
              │                   │                      │
   ┌──────────▼──────┐  ┌────────▼────────┐  ┌─────────▼────────┐
   │  Celery Workers  │  │  Celery Beat    │  │   ML Worker       │
   │  emails/payments │  │  Scheduler      │  │  CF training      │
   └─────────────────┘  └─────────────────┘  └──────────────────┘
```

### Key Architecture Decisions

| Decision | Choice | Rationale |
|---|---|---|
| API Framework | FastAPI | Async-native, automatic OpenAPI, Pydantic v2 integration |
| ORM | SQLAlchemy 2.0 async | Type-safe, asyncpg driver, Alembic migrations |
| Auth | JWT (access + refresh) | Stateless, mobile-friendly, refresh token rotation |
| Background tasks | Celery + RabbitMQ | Reliable delivery, dead-letter queues, priority routing |
| Cache | Redis | Sub-millisecond latency, Pub/Sub for WebSocket scale-out |
| Search | Elasticsearch | Full-text search, faceted filters, relevance tuning |
| ML | scikit-learn (CF) | Low complexity, high compatibility, PyTorch upgrade path |
| Frontend | Next.js 15 (App Router) | RSC for SEO, streaming, ISR, edge runtime ready |
| State | Zustand + React Query | Minimal boilerplate, devtools, server-state separation |

---

## 2. Backend Architecture

### Design Principles

The backend follows **Clean Architecture** with domain-oriented modules:

```
Request → Router → Service → Repository → Database
              ↓
         Schema (Pydantic)
              ↓
         Response
```

**Layer responsibilities:**

- **Routers** (`app/api/*/router.py`) — HTTP concerns only: parse request, call service, return response
- **Services** (`app/services/`) — Business logic, orchestration, transaction boundaries
- **Repositories** (`app/repositories/`) — All database access, queryable abstractions
- **Models** (`app/models/`) — SQLAlchemy ORM definitions (single `__init__.py`)
- **Schemas** (`app/schemas/`) — Pydantic v2 request/response validation
- **ML** (`app/ml/`) — Recommendation engine, preprocessing, evaluation
- **Workers** (`app/workers/`) — Celery task definitions

### Module Structure

```
app/
├── api/                       # API routers (one per domain)
│   ├── auth/router.py         # POST /auth/register|login|refresh|logout
│   ├── users/router.py        # GET|PATCH /users/me
│   ├── products/router.py     # Full CRUD + views + similar
│   ├── categories/router.py   # GET /categories
│   ├── inventory/router.py    # Admin inventory management
│   ├── cart/router.py         # Cart CRUD operations
│   ├── orders/router.py       # Checkout + order lifecycle
│   ├── payments/router.py     # Payment initiation + webhooks
│   ├── recommendations/       # GET /recommendations
│   ├── analytics/router.py    # Event ingestion API
│   ├── chatbot/router.py      # REST + WebSocket chat
│   └── admin/router.py        # Admin dashboard APIs
│
├── core/
│   ├── config/settings.py     # Pydantic BaseSettings (env-driven)
│   ├── database/session.py    # Async engine, session factory, get_db()
│   ├── security/
│   │   ├── tokens.py          # JWT creation, decoding, password hashing
│   │   └── dependencies.py    # get_current_user, require_roles()
│   ├── middleware/            # Rate limiting, request ID, logging
│   └── exceptions/
│       ├── http.py            # Domain exception classes
│       └── handlers.py        # Global FastAPI exception handlers
│
├── models/__init__.py          # All SQLAlchemy models (imports all for Alembic)
├── schemas/__init__.py         # All Pydantic schemas
├── repositories/
│   ├── base.py                # Generic CRUD BaseRepository[ModelT]
│   ├── user_repository.py
│   └── product_repository.py
│
├── services/
│   ├── auth_service.py        # Register, login, token rotation, logout
│   ├── order_service.py       # Full checkout with inventory reservation
│   ├── payment_service.py     # Gateway pattern: Stripe, PayPal, ABA PayWay
│   ├── analytics_service.py   # Event tracking + dashboard aggregations
│   ├── product_service.py     # Product CRUD + slug generation
│   ├── cart_service.py        # Cart management
│   └── coupon_service.py      # Discount code validation
│
├── ml/
│   ├── recommenders/engine.py # Tier-1 popularity, Tier-2 collaborative filter
│   ├── preprocessing/         # Data cleaning, feature engineering
│   └── evaluation/            # Precision@K, NDCG, A/B test helpers
│
├── workers/tasks.py           # Celery tasks (email, analytics, ML training)
└── main.py                    # FastAPI app factory + lifespan events
```

---

## 3. Database Schema

### Entity Relationship Overview

```
users ──< addresses
users ──< refresh_tokens
users ──< orders ──< order_items ──> products
users ──< reviews ──> products
users ──< behavior_events ──> products
users ──  cart ──< cart_items ──> products

categories ──< categories (self-ref: parent)
categories ──< products ──< product_variants
                         ──< product_images
                         ──  inventory
                         ──< reviews

orders ──  payment
       ──  shipment
```

### Key Design Choices

| Table | Key Choice | Why |
|---|---|---|
| `users` | UUID primary key | Avoids sequential ID enumeration attacks |
| `orders` | Denormalised `shipping_address` (JSONB) | Immutable snapshot at checkout time |
| `order_items` | Snapshot `product_name`, `sku`, `unit_price` | Price changes don't affect historical orders |
| `behavior_events` | Append-only, no updates | Audit trail, time-series analytics, easy partitioning |
| `payments` | `metadata` JSONB | Stores gateway-specific raw response for disputes |
| `products` | `attributes` JSONB | Flexible product types without schema migrations |

### Indexes

```sql
-- High-traffic lookups
CREATE INDEX ix_products_category_active  ON products(category_id, is_active);
CREATE INDEX ix_products_slug             ON products(slug);
CREATE INDEX ix_orders_user_status        ON orders(user_id, status);
CREATE INDEX ix_behavior_user_product     ON behavior_events(user_id, product_id);
CREATE INDEX ix_behavior_created_at       ON behavior_events(created_at);

-- Auth
CREATE UNIQUE INDEX ON users(email);
CREATE INDEX ON refresh_tokens(token_hash);
```

---

## 4. API Reference

### Base URL
```
https://api.yourdomain.com/api/v1
```

### Authentication
All protected endpoints require:
```http
Authorization: Bearer <access_token>
```

### Standard Response Envelopes

**Success (list)**
```json
{
  "items": [...],
  "total": 243,
  "page": 1,
  "page_size": 20,
  "pages": 13
}
```

**Error**
```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Product 'blue-widget' not found",
    "details": {}
  }
}
```

### Core Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | — | Create customer account |
| POST | `/auth/login` | — | Get access + refresh tokens |
| POST | `/auth/refresh` | — | Rotate refresh token |
| POST | `/auth/logout` | ✓ | Revoke current refresh token |
| GET | `/auth/me` | ✓ | Current user profile |
| GET | `/products` | — | Paginated product list (filters: q, category, price, featured) |
| GET | `/products/{slug}` | — | Product detail |
| POST | `/products` | Vendor | Create product |
| GET | `/products/{id}/similar` | — | Category-based similar products |
| POST | `/products/{id}/views` | — | Track view event |
| GET | `/categories` | — | All active categories |
| GET | `/cart` | ✓ | Get user cart |
| POST | `/cart/items` | ✓ | Add item to cart |
| DELETE | `/cart/items/{id}` | ✓ | Remove item |
| POST | `/orders/checkout` | ✓ | Full checkout flow |
| GET | `/orders` | ✓ | List user orders |
| POST | `/orders/{id}/cancel` | ✓ | Cancel pending order |
| GET | `/recommendations` | — | Personalised product recommendations |
| POST | `/analytics/events` | — | Track behavior event |
| POST | `/chatbot/message` | — | Send chatbot message |
| WS | `/chatbot/ws/{session}` | — | Real-time WebSocket chat |
| GET | `/admin/dashboard` | Admin | Dashboard KPIs |
| GET | `/admin/revenue` | Admin | Revenue with daily breakdown |
| GET | `/admin/inventory/alerts` | Admin | Low-stock alerts |

---

## 5. Recommendation Engine

### Two-Tier Strategy

**Tier 1 – Popularity-based** (cold-start / anonymous):
- Query `behavior_events` for top-N purchased products in the last 30 days
- Cached in Redis for 10 minutes
- Served to anonymous users and new accounts

**Tier 2 – Collaborative Filtering** (warm users ≥ 5 interactions):
- Builds a user × product implicit feedback matrix
- Weights: Purchase (5×), Add to Cart (3×), Wishlist (2×), View (1×)
- Computes cosine similarity between user vectors
- Recommends products liked by top-10 similar users, not yet seen by current user
- Model trained nightly via Celery Beat task
- Results cached per user for 5 minutes

### Scaling Path

| Stage | Volume | Strategy |
|---|---|---|
| MVP | < 10K users | Memory-based CF (current implementation) |
| Growth | 10K–500K | Pre-computed model saved to Redis, served synchronously |
| Scale | 500K+ | Extract as microservice, integrate ALS/BPR via PySpark or Faiss |
| Enterprise | Millions | Amazon Personalize / Google Recommendations AI |

---

## 6. Payment System

### Gateway Pattern

```
PaymentService
    ↓ get_gateway(provider)
PaymentGateway (abstract)
    ├── StripeGateway        (✅ implemented)
    ├── PayPalGateway        (stub – integrate paypalrestsdk)
    ├── ABAPayWayGateway     (stub – HMAC-SHA512 auth)
    └── KHQRGateway          (future – NBC Cambodia API)
```

All gateways implement:
- `charge(ChargeRequest) → ChargeResult`
- `refund(RefundRequest) → ChargeResult`
- `verify_webhook(payload, signature) → dict`

### Webhook Processing

```
Stripe webhook → POST /payments/webhooks/stripe
    ↓ verify HMAC signature
    ↓ fire Celery task (async, fast response to Stripe)
    ↓ update payment.status
    ↓ if succeeded: trigger order fulfillment
    ↓ send confirmation email
```

---

## 7. Frontend Architecture

### Page Structure (Next.js App Router)

```
app/
├── (marketing)/          # Route group: no auth required
│   ├── page.tsx          # Home
│   └── layout.tsx        # With Navbar + Footer
├── products/
│   ├── page.tsx          # Product listing with filters (Server Component)
│   └── [slug]/page.tsx   # Product detail (ISR)
├── cart/page.tsx         # Shopping cart
├── checkout/page.tsx     # Multi-step checkout (Client Component)
├── auth/
│   ├── login/page.tsx
│   └── register/page.tsx
├── dashboard/            # Protected: requires auth
│   ├── page.tsx          # Order history
│   └── profile/page.tsx  # Profile management
└── admin/                # Protected: requires admin role
    ├── page.tsx           # Dashboard overview
    ├── products/          # Product management
    ├── orders/            # Order management
    └── analytics/         # Charts and reports
```

### State Management

| State Type | Tool | Where |
|---|---|---|
| Auth (user, tokens) | Zustand + persist | `store/auth-store.ts` |
| Cart (items, count) | Zustand + persist | `store/cart-store.ts` |
| Server data (products, orders) | React Query | Per-page hooks |
| Form state | React Hook Form + Zod | Per-form component |
| UI state (modals, drawers) | Local useState | Per-component |

### Data Fetching Strategy

```
Static pages (home, product listing):  Next.js RSC + ISR (revalidate: 60s)
Dynamic user data (cart, orders):      React Query (client-side)
Admin dashboard:                        React Query with 30s refresh
Real-time chat:                         WebSocket (native browser API)
```

---

## 8. DevOps & Infrastructure

### Docker Services

| Service | Image | Purpose |
|---|---|---|
| `api` | Custom Python 3.12 | FastAPI (3 replicas in prod) |
| `worker` | Same | Celery workers (email, payments) |
| `beat` | Same | Celery scheduler |
| `frontend` | Custom Node.js 20 | Next.js |
| `postgres` | postgres:16-alpine | Primary database |
| `redis` | redis:7-alpine | Cache + message backend |
| `rabbitmq` | rabbitmq:3.13-management | Celery broker |
| `elasticsearch` | elastic 8.13 | Product search (opt-in profile) |
| `nginx` | nginx:1.26-alpine | Reverse proxy (opt-in profile) |

### Kubernetes Readiness

- Stateless API pods → scale horizontally with HPA (CPU + memory triggers)
- Health checks: `/health` endpoint for liveness + readiness probes
- `preStop` hook (5s sleep) for graceful zero-downtime rolling updates
- Secrets via `kubectl create secret` (never in YAML)
- Config via `ConfigMap` + environment variables

### CI/CD Skeleton

```yaml
# .github/workflows/ci.yml
on: [push, pull_request]
jobs:
  test:
    - pip install -r requirements.txt
    - pytest app/tests/ --cov=app --cov-report=xml
  lint:
    - ruff check app/
    - mypy app/ --strict
  build:
    - docker build -f docker/Dockerfile.api --target production .
    - docker push registry/ecommerce-api:${{ github.sha }}
  deploy:
    - kubectl set image deployment/ecommerce-api api=registry/ecommerce-api:${{ github.sha }}
    - kubectl rollout status deployment/ecommerce-api
```

---

## 9. Security Model

### Authentication Flow

```
1. POST /auth/login → access_token (30 min) + refresh_token (7 days)
2. Client sends: Authorization: Bearer <access_token>
3. On 401: POST /auth/refresh → new token pair (token rotation)
4. Old refresh token immediately invalidated (prevents replay)
5. POST /auth/logout-all → revoke all sessions (force sign-out)
```

### Security Controls

| Control | Implementation |
|---|---|
| Password hashing | bcrypt (12 rounds) |
| JWT signing | HS256 with 256-bit secret |
| Refresh token storage | SHA-256 hash in DB (raw token only in response) |
| CORS | Allowlist-based (`BACKEND_CORS_ORIGINS`) |
| Rate limiting | Redis-based sliding window (100 req/60s default) |
| SQL injection | SQLAlchemy ORM with parameterised queries |
| Input validation | Pydantic v2 strict mode on all endpoints |
| Webhook verification | HMAC signature check per gateway |
| Secrets | Environment variables only (never in code/git) |

---

## 10. Testing Strategy

### Test Pyramid

```
                    ▲
                   /E2E\        Playwright: critical user journeys
                  /─────\       (checkout, auth, search)
                 /  Int  \      pytest + real DB: API integration tests
                /─────────\     (router → service → repository → PostgreSQL)
               /   Unit    \    pytest-asyncio: service + repository tests
              /─────────────\   (in-memory SQLite for isolation)
```

### Running Tests

```bash
# Unit tests (fast, no external services)
pytest app/tests/unit/ -v

# Integration tests (requires PostgreSQL)
docker compose up postgres -d
pytest app/tests/integration/ -v

# With coverage
pytest --cov=app --cov-report=html app/tests/
open htmlcov/index.html

# Frontend
cd frontend && npm test
```

### Test Fixtures

```python
# Shared fixtures in app/tests/conftest.py
@pytest.fixture async def db():          # In-memory SQLite session
@pytest.fixture async def auth_client(): # TestClient with auth headers
@pytest.fixture def user_factory():      # Factory boy user creation
@pytest.fixture def product_factory():   # Factory boy product creation
```

---

## 11. Development Roadmap

### Phase 1 — Foundation (Weeks 1–3) ✅
- [x] Project structure and clean architecture setup
- [x] PostgreSQL schema with all domain models
- [x] JWT authentication with refresh token rotation
- [x] User registration, login, RBAC
- [x] FastAPI application factory with middleware
- [x] Docker Compose development environment

### Phase 2 — Core Commerce (Weeks 4–6)
- [ ] Product CRUD with image upload (S3)
- [ ] Category tree management
- [ ] Elasticsearch product indexing + search
- [ ] Inventory management with atomic stock reservation
- [ ] Reviews and ratings system

### Phase 3 — Transactions (Weeks 7–9)
- [ ] Cart management (persistent + guest)
- [ ] Complete checkout workflow
- [ ] Stripe payment integration
- [ ] ABA PayWay / KHQR integration
- [ ] Order lifecycle + status updates
- [ ] Invoice generation (PDF)
- [ ] Email notifications via Celery

### Phase 4 — Intelligence (Weeks 10–12)
- [ ] Recommendation engine (collaborative filtering)
- [ ] Analytics dashboard (revenue, funnel, customers)
- [ ] Chatbot with FAQ + LLM integration
- [ ] Coupon and promotion system
- [ ] A/B testing framework for recommendations

### Phase 5 — Production Hardening (Weeks 13–15)
- [ ] Kubernetes deployment manifests
- [ ] CI/CD pipeline (GitHub Actions)
- [ ] Monitoring (Prometheus + Grafana)
- [ ] Distributed tracing (OpenTelemetry)
- [ ] Load testing (Locust)
- [ ] Security audit

---

## 12. Getting Started

### Prerequisites
- Docker Desktop 4.x+
- Python 3.12+ (for local dev)
- Node.js 20+ (for local frontend dev)

### Quick Start

```bash
# 1. Clone and configure
git clone https://github.com/yourorg/ecommerce-platform
cd ecommerce-platform
cp .env.example .env
# Edit .env: set SECRET_KEY, POSTGRES_PASSWORD

# 2. Start all services
docker compose up -d

# 3. Run database migrations
docker compose exec api alembic upgrade head

# 4. Seed development data (optional)
docker compose exec api python scripts/seed_data.py

# 5. Access services
# API docs:       http://localhost:8000/docs
# Frontend:       http://localhost:3000
# RabbitMQ UI:    http://localhost:15672  (guest/guest)
# PgAdmin:        http://localhost:5050   (optional profile)
```

### Environment Variables

```bash
# Required
SECRET_KEY=your-256-bit-secret-key-here
POSTGRES_PASSWORD=your-postgres-password

# Optional (feature flags)
STRIPE_SECRET_KEY=sk_test_...
AWS_ACCESS_KEY_ID=...
ELASTICSEARCH_URL=http://elasticsearch:9200  # if using --profile search
```

### Development Commands

```bash
# Backend
docker compose exec api alembic revision --autogenerate -m "add xyz"
docker compose exec api alembic upgrade head
docker compose exec api pytest app/tests/unit/

# Frontend
cd frontend
npm run dev          # http://localhost:3000
npm run type-check   # TypeScript validation
npm run build        # Production build

# Workers
docker compose logs -f worker beat

# Database shell
docker compose exec postgres psql -U postgres ecommerce
```

---

*Built with ❤️ as a production-grade reference implementation.*  
*Architecture designed for 10 users today and 10 million users tomorrow.*
