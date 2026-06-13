import Link from "next/link";
import type { Category } from "@/src/types/api";

const CATEGORY_EMOJIS: Record<string, string> = {
  electronics: "💻",
  clothing: "👕",
  books: "📚",
  home: "🏠",
  sports: "⚽",
  beauty: "💄",
  toys: "🧸",
  food: "🍎",
};

export function CategoryGrid({ categories }: { categories: Category[] }) {
  const topLevel = categories.filter((c) => !c.parent_id).slice(0, 8);
  if (topLevel.length === 0) {
    return (
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {[
          "Electronics",
          "Clothing",
          "Books",
          "Home & Garden",
          "Sports",
          "Beauty",
          "Toys",
          "Food",
        ].map((name) => (
          <Link
            key={name}
            href={`/products?q=${encodeURIComponent(name)}`}
            className="group flex flex-col items-center gap-3 p-6 rounded-xl bg-gray-50 dark:bg-gray-800 hover:bg-brand-50 dark:hover:bg-brand-950 border border-transparent hover:border-brand-200 dark:hover:border-brand-800 transition-all"
          >
            <span className="text-3xl">
              {CATEGORY_EMOJIS[name.toLowerCase().split(" ")[0]] ?? "📦"}
            </span>
            <span className="text-sm font-semibold text-gray-700 dark:text-gray-300 group-hover:text-brand-700 dark:group-hover:text-brand-300 text-center">
              {name}
            </span>
          </Link>
        ))}
      </div>
    );
  }
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
      {topLevel.map((cat) => (
        <Link
          key={cat.id}
          href={`/products?category_id=${cat.id}`}
          className="group flex flex-col items-center gap-3 p-6 rounded-xl bg-gray-50 dark:bg-gray-800 hover:bg-brand-50 dark:hover:bg-brand-950 border border-transparent hover:border-brand-200 dark:hover:border-brand-800 transition-all"
        >
          <span className="text-3xl">
            {CATEGORY_EMOJIS[cat.slug.split("-")[0]] ?? "📦"}
          </span>
          <span className="text-sm font-semibold text-gray-700 dark:text-gray-300 group-hover:text-brand-700 dark:group-hover:text-brand-300 text-center">
            {cat.name}
          </span>
        </Link>
      ))}
    </div>
  );
}
