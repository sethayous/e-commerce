import Link from "next/link";
import { Edit2, Trash2 } from "lucide-react";
import type { VendorProduct } from "@/src/types/vendor";
import { formatCurrency, formatRating } from "@/src/lib/utils/format";

interface ProductRowProps {
  product: VendorProduct;
  onDeleteClick: (productId: string) => void;
}

/** One row in the products table. */
export function ProductRow({ product, onDeleteClick }: ProductRowProps) {
  const stockColor =
    product.stock <= 5
      ? "text-red-500"
      : product.stock <= 20
        ? "text-yellow-500"
        : "text-green-600";

  return (
    <tr className="hover:bg-gray-50 dark:hover:bg-gray-800/30">
      <td className="px-4 py-3 max-w-45">
        <p className="font-medium text-gray-900 dark:text-white truncate">
          {product.name}
        </p>
      </td>
      <td className="px-4 py-3 font-mono text-xs text-gray-500">
        {product.sku}
      </td>
      <td className="px-4 py-3 font-semibold">
        {formatCurrency(product.base_price)}
        {product.sale_price && (
          <span className="ml-1 text-xs text-red-500">
            {formatCurrency(product.sale_price)}
          </span>
        )}
      </td>
      <td className="px-4 py-3">
        <span className={`font-semibold ${stockColor}`}>{product.stock}</span>
      </td>
      <td className="px-4 py-3 text-gray-500">
        {formatRating(product.average_rating)} ⭐
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center gap-1">
          <Link
            href={`/vendor/products/${product.id}/edit`}
            className="p-1.5 text-gray-400 hover:text-orange-500 transition-colors"
            title="Edit"
          >
            <Edit2 className="w-4 h-4" />
          </Link>
          <button
            onClick={() => onDeleteClick(product.id)}
            className="p-1.5 text-gray-400 hover:text-red-500 transition-colors"
            title="Delete"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </td>
    </tr>
  );
}
