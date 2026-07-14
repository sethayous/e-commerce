import type {
  PaginatedResponse,
  Review,
  ReviewSubmissionRequest,
} from "@/src/types/api";
import { apiFetch, buildQuery, jsonBody } from "./client";

export const reviewsApi = {
  list: (productId: string, page = 1, pageSize = 10) =>
    apiFetch<PaginatedResponse<Review>>(
      `/products/${productId}/reviews${buildQuery({ page, page_size: pageSize })}`,
    ),
  create: (productId: string, payload: ReviewSubmissionRequest) =>
    apiFetch<Review>(`/products/${productId}/reviews`, {
      method: "POST",
      body: jsonBody(payload),
    }),
  markHelpful: (reviewId: string) =>
    apiFetch<Review>(`/reviews/${reviewId}/helpful`, { method: "POST" }),
};
