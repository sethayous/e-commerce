import type {
  PaginatedResponse,
  ProductCreateRequest,
  ProductDetail,
  ProductImage,
  ProductImageUpdateRequest,
  ProductListItem,
  ProductListParams,
  ProductUpdateRequest,
  ProductVariant,
  ProductVariantCreateRequest,
  ProductVariantUpdateRequest,
  RecommendationResponse,
  StorefrontResponse,
} from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const productsApi = {
  list: (params: ProductListParams = {}) =>
    apiFetch<PaginatedResponse<ProductListItem>>(
      `/products${buildQuery(params as Record<string, unknown>)}`,
    ),
  getBySlug: (slug: string) =>
    apiFetch<ProductDetail>(`/products/slug/${encodeURIComponent(slug)}`),
  get: (slug: string) =>
    apiFetch<ProductDetail>(`/products/slug/${encodeURIComponent(slug)}`),
  store: (
    username: string,
    params: Pick<ProductListParams, "page" | "page_size" | "sort_by" | "sort_dir"> = {},
  ) =>
    apiFetch<StorefrontResponse>(
      `/products/store/${encodeURIComponent(username)}${buildQuery(params as Record<string, unknown>)}`,
    ),
  create: (payload: ProductCreateRequest) =>
    apiFetch<ProductDetail>("/products", {
      method: "POST",
      body: jsonBody(payload),
    }),
  update: (productId: string, payload: ProductUpdateRequest) =>
    apiFetch<ProductDetail>(`/products/${productId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  remove: (productId: string) =>
    apiFetch<void>(`/products/${productId}`, { method: "DELETE" }),

  variants: (productId: string, activeOnly = false) =>
    apiFetch<ProductVariant[]>(
      `/products/${productId}/variants${buildQuery({ active_only: activeOnly })}`,
    ),
  createVariant: (productId: string, payload: ProductVariantCreateRequest) =>
    apiFetch<ProductVariant>(`/products/${productId}/variants`, {
      method: "POST",
      body: jsonBody(payload),
    }),
  updateVariant: (variantId: string, payload: ProductVariantUpdateRequest) =>
    apiFetch<ProductVariant>(`/products/variants/${variantId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  removeVariant: (variantId: string) =>
    apiFetch<ProductVariant>(`/products/variants/${variantId}`, {
      method: "DELETE",
    }),

  images: (productId: string) =>
    apiFetch<ProductImage[]>(`/products/${productId}/images`),
  uploadImage: (
    productId: string,
    file: File,
    options: {
      altText?: string;
      isPrimary?: boolean;
      sortOrder?: number;
    } = {},
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (options.altText) form.append("alt_text", options.altText);
    form.append("is_primary", String(options.isPrimary ?? false));
    form.append("sort_order", String(options.sortOrder ?? 0));
    return apiFetch<ProductImage>(`/products/${productId}/images/upload`, {
      method: "POST",
      body: form,
    });
  },
  updateImage: (imageId: string, payload: ProductImageUpdateRequest) =>
    apiFetch<ProductImage>(`/products/images/${imageId}`, {
      method: "PATCH",
      body: jsonBody(payload),
    }),
  setPrimaryImage: (imageId: string) =>
    apiFetch<ProductImage>(`/products/images/${imageId}/primary`, {
      method: "PUT",
    }),
  removeImage: (imageId: string) =>
    apiFetch<void>(`/products/images/${imageId}`, { method: "DELETE" }),

  similar: (productId: string, limit = 8) =>
    apiFetch<RecommendationResponse>(
      `/products/${productId}/similar${buildQuery({ limit })}`,
    ),
};
