/**
 * Friendly aliases around the generated OpenAPI contract.
 *
 * `openapi.d.ts` is generated from the running FastAPI application's
 * `/openapi.json`; this file keeps component imports readable throughout the UI.
 */
import type { components } from "./openapi";

type Schema = components["schemas"];

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

// Authentication and users
export type RegisterRequest = Schema["RegisterRequest"];
export type LoginRequest = Schema["LoginRequest"];
export type RefreshRequest = Schema["RefreshRequest"];
export type TokenResponse = Schema["TokenResponse"];
export type UserRole = Schema["UserRole"];
export type UserResponse = Schema["UserResponse"] & {
  aba_qr_url?: string | null;
};
export type ProfileUpdateRequest = Schema["ProfileUpdateRequest"];
export type ChangePasswordRequest = Schema["ChangePasswordRequest"];
export type RefreshTokenSession = Schema["RefreshTokenSessionResponse"];
export type Address = Schema["AddressResponse"];
export type AddressCreateRequest = Schema["AddressCreateRequest"];
export type AddressUpdateRequest = Schema["AddressUpdateRequest"];

export interface PaymentMethodBillingAddress {
  line1?: string | null;
  line2?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  country?: string | null;
}

export interface SavedPaymentMethod {
  id: string;
  provider: string;
  label: string;
  card_brand: string;
  card_last4: string;
  exp_month: number;
  exp_year: number;
  cardholder_name?: string | null;
  billing_address?: PaymentMethodBillingAddress | null;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface PaymentMethodSetupResponse {
  client_secret: string;
}

export interface PaymentMethodSyncRequest {
  setup_intent_id: string;
  label: string;
  is_default?: boolean;
}

export interface SavedPaymentMethodUpdateRequest {
  label?: string;
  cardholder_name?: string | null;
  billing_address?: PaymentMethodBillingAddress | null;
}

// Catalog
export type Category = Schema["CategoryResponse"];
export type ProductImage = Schema["ProductImageResponse"];
export type VariantInventory = Schema["VariantInventoryResponse"];
export type ProductVariant = Schema["ProductVariantResponse"];
export type ProductListItem = Schema["ProductListItem"];
export interface StoreVendor {
  id: string;
  username: string;
  full_name: string;
  avatar_url?: string | null;
}
export type ProductDetail = Omit<
  Schema["ProductDetailResponse"],
  "images" | "variants" | "vendor"
> & {
  images: ProductImage[];
  variants: ProductVariant[];
  vendor: StoreVendor;
};
export interface StorefrontResponse extends PaginatedResponse<ProductListItem> {
  vendor: StoreVendor;
}
export interface WishlistProduct extends ProductListItem {
  is_active: boolean;
  vendor: StoreVendor;
}
export interface WishlistItem {
  id: string;
  product_id: string;
  product: WishlistProduct;
  created_at: string;
}
export interface WishlistIdsResponse {
  product_ids: string[];
}
export type ProductCreateRequest = Schema["ProductCreateRequest"];
export type ProductUpdateRequest = Schema["ProductUpdateRequest"];
export type ProductVariantCreateRequest =
  Schema["ProductVariantCreateRequest"];
export type ProductVariantUpdateRequest =
  Schema["ProductVariantUpdateRequest"];
export type ProductImageUpdateRequest = Schema["ProductImageUpdateRequest"];
export type Inventory = Schema["InventoryResponse"];
export type InventoryUpdateRequest = Schema["InventoryUpdateRequest"];
export type InventoryAdjustmentRequest = Schema["InventoryAdjustmentRequest"];
export type InventoryTransaction = Schema["InventoryTransactionResponse"];
export type InventoryTransactionType = Schema["InventoryTransactionType"];

export type ProductSortBy =
  | "created_at"
  | "base_price"
  | "average_rating"
  | "view_count";
export type SortDirection = "asc" | "desc";

export interface ProductListParams {
  q?: string;
  category_id?: string;
  min_price?: number;
  max_price?: number;
  is_featured?: boolean;
  page?: number;
  page_size?: number;
  sort_by?: ProductSortBy;
  sort_dir?: SortDirection;
}

// Cart and checkout
export type CartItemRequest = Schema["CartItemRequest"];
export type CartProductSummary = Schema["CartProductSummary"];
export type CartVariantSummary = Schema["CartVariantSummary"];
export type CartItem = Omit<Schema["CartItemResponse"], "total_price"> & {
  total_price: string;
};
export type CartResponse = Omit<Schema["CartResponse"], "items" | "subtotal"> & {
  items: CartItem[];
  subtotal: string;
};
export type CouponCodeRequest = Schema["CouponCodeRequest"];
export type PaymentProvider = Schema["PaymentProvider"];
export type CheckoutRequest = Schema["CheckoutRequest"];

/** Concrete address shape used by the checkout form. */
export interface ShippingAddress {
  full_name: string;
  phone?: string;
  address_line1: string;
  address_line2?: string;
  city: string;
  state?: string;
  country: string;
  postal_code: string;
}

// Orders, payments and logistics
export type OrderStatus = Schema["OrderStatus"];
export type PaymentStatus = Schema["PaymentStatus"];
export type OrderItem = Schema["OrderItemResponse"] & {
  vendor_id: string;
  fulfillment_id: string;
  product_image_url?: string | null;
};
export interface OrderFulfillment {
  id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_username: string;
  vendor_avatar_url?: string | null;
  aba_qr_url?: string | null;
  status: OrderStatus;
  payment_status: PaymentStatus;
  payment_submitted_at?: string | null;
  payment_confirmed_at?: string | null;
  subtotal: string;
  shipping_amount: string;
  total_amount: string;
  items: OrderItem[];
}
export type OrderResponse = Omit<
  Schema["OrderResponse"],
  "items" | "fulfillments" | "shipping_address"
> & {
  items: OrderItem[];
  fulfillments: OrderFulfillment[];
  shipping_address: ShippingAddress;
};
export type Payment = Schema["PaymentResponse"];

export interface PaymentProcessRequest {
  order_id: string;
  provider: PaymentProvider;
  payment_method_token?: string;
}

export interface PaymentCompletionRequest {
  order_id: string;
  provider: PaymentProvider;
  provider_payment_id?: string;
}

export interface PaymentAction {
  type:
    | "none"
    | "redirect"
    | "form"
    | "embedded"
    | "paypal_card"
    | "vendor_qr";
  url?: string | null;
  method: "GET" | "POST";
  fields?: Record<string, string> | null;
  client_secret?: string | null;
  client_token?: string | null;
  vendor_qr_payments?: VendorQrPayment[] | null;
}

export interface VendorQrPayment {
  fulfillment_id: string;
  vendor_id: string;
  vendor_name: string;
  vendor_username: string;
  qr_url: string;
  amount: string;
  currency: string;
}

export interface PaymentInitiationResponse {
  payment: Payment;
  action: PaymentAction;
}

export interface AbaPaymentSubmissionResponse {
  order_id: string;
  submitted_at: string;
  fulfillment_count: number;
}

export type Shipment = Schema["ShipmentResponse"];

// Reviews, recommendations and behavior analytics
export type Review = Schema["ReviewResponse"];
export type ReviewSubmissionRequest = Schema["ReviewSubmissionRequest"];
export type RecommendationItem = Schema["RecommendationItem"];
export type RecommendationResponse = Schema["RecommendationResponse"];
export type EventType = Schema["EventType"];
export type BehaviorEventCreateRequest =
  Schema["BehaviorEventCreateRequest"];

// Chatbot
export type ChatbotConversation = Schema["ChatbotConversationResponse"];
export type ChatbotConversationCreateRequest =
  Schema["ChatbotConversationCreateRequest"];
export type ChatMessageRequest = Schema["ChatMessageRequest"];

// Coupons
export type Coupon = Schema["CouponResponse"];
export interface CouponPublic {
  id: string;
  code: string;
  description?: string | null;
  discount_type: "percentage" | "fixed";
  discount_value: string;
  minimum_order_amount: string;
  max_uses?: number | null;
  current_uses: number;
  starts_at?: string | null;
  expires_at?: string | null;
}
export type CouponCreateRequest = Schema["CouponCreateRequest"];
export type CouponUpdateRequest = Schema["CouponUpdateRequest"];
