"use client";

import { useRouter } from "next/navigation";

interface SearchParams {
  q?: string;
  category_id?: string;
  min_price?: string;
  max_price?: string;
  is_featured?: string;
  sort_by?: string;
  sort_dir?: string;
  page?: string;
}

interface Props {
  searchParams: SearchParams;
}

const SORT_OPTIONS = [
  { label: "Newest", sort_by: "created_at", sort_dir: "desc" },
  { label: "Price: Low → High", sort_by: "base_price", sort_dir: "asc" },
  { label: "Price: High → Low", sort_by: "base_price", sort_dir: "desc" },
  { label: "Top Rated", sort_by: "average_rating", sort_dir: "desc" },
  { label: "Most Popular", sort_by: "view_count", sort_dir: "desc" },
];

export function ProductSort({ searchParams }: Props) {
  const router = useRouter();
  const currentKey = `${searchParams.sort_by ?? "created_at"}_${searchParams.sort_dir ?? "desc"}`;

  function handleChange(e: React.ChangeEvent<HTMLSelectElement>) {
    const [sort_by, sort_dir] = e.target.value.split("_dir_");
    const params = new URLSearchParams();
    Object.entries({ ...searchParams, sort_by, sort_dir, page: "1" }).forEach(
      ([k, v]) => {
        if (v) params.set(k, v);
      },
    );
    router.push(`/products?${params.toString()}`);
  }

  return (
    <select
      aria-label="Sort products"
      value={`${searchParams.sort_by ?? "created_at"}_dir_${searchParams.sort_dir ?? "desc"}`}
      onChange={handleChange}
      className="text-sm border border-gray-200 dark:border-gray-700 rounded-lg px-3 py-1.5 bg-white dark:bg-gray-900 text-gray-700 dark:text-gray-300 focus:outline-none focus:ring-2 focus:ring-brand-400"
    >
      {SORT_OPTIONS.map((opt) => (
        <option
          key={`${opt.sort_by}_dir_${opt.sort_dir}`}
          value={`${opt.sort_by}_dir_${opt.sort_dir}`}
        >
          {opt.label}
        </option>
      ))}
    </select>
  );
}
