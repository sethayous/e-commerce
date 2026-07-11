"use client";
import { useState } from "react";
import Link from "next/link";
import { Package, Plus, Search } from "lucide-react";
import {
  useDeleteProduct,
  useVendorProducts,
} from "@/src/hooks/use-vendor-products";
import { ProductRow } from "./product-row";
import { DeleteProductModal } from "./delete-product-modal";

/**
 * Searchable products table, plus its own delete-confirmation flow.
 * Owns its search state and query directly (rather than receiving props
 * from VendorDashboard) since nothing outside this tab needs product
 * data — this component only ever mounts while the Products tab is
 * active, which is what makes fetching lazily just like the original
 * page's `loadProducts()`.
 */
export function ProductsTab() {
  const [search, setSearch] = useState("");
  const [deleteConfirmId, setDeleteConfirmId] = useState<string | null>(null);

  const { data: products = [] } = useVendorProducts(search);
  const { mutate: deleteProduct } = useDeleteProduct();

  function confirmDelete() {
    if (!deleteConfirmId) return;
    deleteProduct(deleteConfirmId);
    setDeleteConfirmId(null);
  }

  return (
    <>
      <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
        <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
          <h2 className="font-semibold text-gray-900 dark:text-white">
            My Products ({products.length})
          </h2>
          <div className="flex gap-2 w-full sm:w-auto">
            <div className="relative flex-1 sm:w-64">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                type="search"
                placeholder="Search…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-orange-500"
              />
            </div>
            <Link
              href="/vendor/products/new"
              className="flex items-center gap-1.5 text-sm font-medium px-3 py-2 bg-orange-500 hover:bg-orange-600 text-white rounded-lg"
            >
              <Plus className="w-4 h-4" />
              Add
            </Link>
          </div>
        </div>
        {products.length === 0 ? (
          <div className="py-16 text-center text-gray-400">
            <Package className="w-10 h-10 mx-auto mb-2 opacity-30" />
            <p className="mb-3">No products yet</p>
            <Link
              href="/vendor/products/new"
              className="text-sm text-orange-500 font-medium hover:text-orange-600"
            >
              + Add your first product
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
                  {[
                    "Product",
                    "SKU",
                    "Price",
                    "Stock",
                    "Rating",
                    "Actions",
                  ].map((h) => (
                    <th
                      key={h}
                      className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide"
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50 dark:divide-gray-800">
                {products.map((p) => (
                  <ProductRow
                    key={p.id}
                    product={p}
                    onDeleteClick={setDeleteConfirmId}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {deleteConfirmId && (
        <DeleteProductModal
          onCancel={() => setDeleteConfirmId(null)}
          onConfirm={confirmDelete}
        />
      )}
    </>
  );
}
