import Link from 'next/link'
import { Download, Plus } from 'lucide-react'

interface VendorHeaderProps {
  fullName?: string
  email?: string
  onExport: () => void
  exporting: boolean
}

/** Page title, vendor identity, and the export/add-product actions. */
export function VendorHeader({ fullName, email, onExport, exporting }: VendorHeaderProps) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Vendor Portal</h1>
        <p className="text-sm text-gray-500 mt-0.5">
          {fullName} · {email}
        </p>
      </div>
      <div className="flex gap-2">
        <button
          onClick={onExport}
          disabled={exporting}
          className="flex items-center gap-2 text-sm px-4 py-2 rounded-lg border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-50"
        >
          <Download className="w-4 h-4" />
          {exporting ? 'Exporting…' : 'Export CSV'}
        </button>
        <Link
          href="/vendor/products/new"
          className="flex items-center gap-2 text-sm font-semibold px-4 py-2 rounded-lg bg-orange-500 hover:bg-orange-600 text-white"
        >
          <Plus className="w-4 h-4" />
          Add Product
        </Link>
      </div>
    </div>
  )
}
