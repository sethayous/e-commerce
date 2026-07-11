import { AlertTriangle } from 'lucide-react'

interface DeleteProductModalProps {
  onCancel: () => void
  onConfirm: () => void
}

/** Confirmation overlay shown before permanently deactivating a product. */
export function DeleteProductModal({ onCancel, onConfirm }: DeleteProductModalProps) {
  return (
    <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
      <div className="bg-white dark:bg-gray-900 rounded-2xl p-6 max-w-sm w-full shadow-2xl">
        <div className="flex items-center gap-3 mb-4">
          <div className="w-10 h-10 rounded-full bg-red-100 flex items-center justify-center">
            <AlertTriangle className="w-5 h-5 text-red-500" />
          </div>
          <h3 className="font-bold text-gray-900 dark:text-white">Delete Product</h3>
        </div>
        <p className="text-sm text-gray-500 mb-6">
          This will permanently deactivate the product and remove it from all listings.
        </p>
        <div className="flex gap-3">
          <button
            onClick={onCancel}
            className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-700 text-sm font-medium text-gray-700 dark:text-gray-300"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            className="flex-1 py-2.5 rounded-xl bg-red-500 hover:bg-red-600 text-white text-sm font-semibold"
          >
            Delete
          </button>
        </div>
      </div>
    </div>
  )
}
