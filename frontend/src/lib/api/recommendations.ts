import type { RecommendationResponse } from "@/src/types/api";
import { apiFetch, buildQuery } from "./client";

export interface RecommendationModelStatus {
  ready: boolean;
  active_version: string | null;
  generated_at: string | null;
  metrics: Record<string, number>;
  source: "redis" | "artifact" | "sql_fallback" | string;
}

export const recommendationsApi = {
  personalized: (limit = 10) =>
    apiFetch<RecommendationResponse>(
      `/recommendations${buildQuery({ limit })}`,
    ),
  similar: (productId: string, limit = 8) =>
    apiFetch<RecommendationResponse>(
      `/recommendations/similar/${productId}${buildQuery({ limit })}`,
    ),
  status: () => apiFetch<RecommendationModelStatus>("/recommendations/status"),
};
