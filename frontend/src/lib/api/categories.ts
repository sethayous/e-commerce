import type { Category } from "@/src/types/api";
import { apiFetch, buildQuery } from "./client";

export const categoriesApi = {
  list: (includeChildren = false) =>
    apiFetch<Category[]>(
      `/categories${buildQuery({ include_children: includeChildren })}`,
    ),
  getBySlug: (slug: string) =>
    apiFetch<Category>(`/categories/slug/${encodeURIComponent(slug)}`),
};
