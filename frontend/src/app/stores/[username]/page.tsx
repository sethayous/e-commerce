import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PackageSearch, Store } from "lucide-react";
import { api, resolveMediaUrl } from "@/src/lib/api";
import { ProductCard } from "@/src/components/features/product-card";

interface Props {
  params: Promise<{ username: string }>;
  searchParams: Promise<{ page?: string }>;
}

async function getStore(username: string, page = 1) {
  try {
    return await api.products.store(username, {
      page,
      page_size: 24,
      sort_by: "created_at",
      sort_dir: "desc",
    });
  } catch {
    notFound();
  }
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { username } = await params;
  const store = await getStore(username);
  return {
    title: `${store.vendor.full_name} – PhsarKhmer Store`,
    description: `Browse products sold by ${store.vendor.full_name} on PhsarKhmer.`,
  };
}

export default async function StorefrontPage({ params, searchParams }: Props) {
  const { username } = await params;
  const query = await searchParams;
  const requestedPage = Number(query.page ?? "1");
  const page = Number.isFinite(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const store = await getStore(username, page);

  return (
    <main className="mx-auto max-w-7xl px-4 py-8">
      <nav className="mb-6 flex items-center gap-2 text-sm text-gray-500">
        <Link href="/" className="hover:text-brand-600">
          Home
        </Link>
        <span>/</span>
        <span className="text-gray-900 dark:text-white">{store.vendor.full_name}</span>
      </nav>

      <section className="mb-8 overflow-hidden rounded-3xl border border-gray-100 bg-white shadow-sm dark:border-gray-800 dark:bg-gray-900">
        <div className="h-24 bg-gradient-to-r from-brand-500 via-orange-400 to-amber-300 sm:h-32" />
        <div className="flex flex-col gap-4 px-5 pb-6 sm:flex-row sm:items-end sm:px-8">
          <div className="-mt-10 flex h-24 w-24 shrink-0 items-center justify-center overflow-hidden rounded-2xl border-4 border-white bg-brand-50 text-brand-600 shadow dark:border-gray-900 dark:bg-brand-950 dark:text-brand-300">
            {store.vendor.avatar_url ? (
              <Image
                src={resolveMediaUrl(store.vendor.avatar_url)}
                alt={store.vendor.full_name}
                width={96}
                height={96}
                unoptimized
                className="h-full w-full object-cover"
              />
            ) : (
              <Store className="h-10 w-10" />
            )}
          </div>
          <div className="min-w-0 flex-1 pb-1">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-brand-600 dark:text-brand-400">
              Official PhsarKhmer Store
            </p>
            <h1 className="mt-1 truncate text-3xl font-bold text-gray-900 dark:text-white">
              {store.vendor.full_name}
            </h1>
            <p className="mt-1 text-sm text-gray-500 dark:text-gray-400">
              @{store.vendor.username} · {store.total} product{store.total === 1 ? "" : "s"}
            </p>
          </div>
        </div>
      </section>

      {store.items.length > 0 ? (
        <>
          <div className="mb-5 flex items-center justify-between gap-3">
            <h2 className="text-xl font-bold text-gray-900 dark:text-white">
              Products from this store
            </h2>
            <span className="text-sm text-gray-500">
              Page {store.page} of {Math.max(store.pages, 1)}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {store.items.map((product, index) => (
              <ProductCard key={product.id} product={product} priority={index < 4} />
            ))}
          </div>

          {store.pages > 1 && (
            <div className="mt-10 flex items-center justify-center gap-3">
              {store.page > 1 && (
                <Link
                  href={`/stores/${encodeURIComponent(store.vendor.username)}?page=${store.page - 1}`}
                  className="rounded-xl border border-gray-200 px-5 py-2.5 text-sm font-semibold text-gray-700 hover:border-brand-300 hover:text-brand-600 dark:border-gray-700 dark:text-gray-200"
                >
                  Previous
                </Link>
              )}
              {store.page < store.pages && (
                <Link
                  href={`/stores/${encodeURIComponent(store.vendor.username)}?page=${store.page + 1}`}
                  className="rounded-xl bg-brand-500 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-600"
                >
                  Next
                </Link>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="rounded-2xl border border-dashed border-gray-200 py-16 text-center dark:border-gray-700">
          <PackageSearch className="mx-auto h-12 w-12 text-gray-300" />
          <h2 className="mt-4 text-lg font-semibold text-gray-900 dark:text-white">
            This store has no active products yet
          </h2>
          <Link href="/products" className="mt-4 inline-block font-semibold text-brand-600">
            Browse all products
          </Link>
        </div>
      )}
    </main>
  );
}
