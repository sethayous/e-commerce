import { UserCheck, UserX } from "lucide-react";
{
  /* Vendors */
}
{
  tab === "vendors" && (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
      <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex gap-3 items-center justify-between flex-wrap">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          Vendor Accounts
        </h2>
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="search"
            placeholder="Search vendors…"
            value={vendorSearch}
            onChange={(e) => setVendorSearch(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-orange-500"
          />
        </div>
      </div>
      {filteredVendors.length === 0 ? (
        <div className="py-12 text-center text-gray-400">No vendors found</div>
      ) : (
        filteredVendors.map((v: any) => (
          <div
            key={v.id}
            className="flex items-center justify-between px-5 py-4 border-b border-gray-50 dark:border-gray-800 last:border-0 hover:bg-gray-50 dark:hover:bg-gray-800/30"
          >
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-full bg-orange-100 flex items-center justify-center text-orange-600 font-bold text-sm">
                {v.full_name.charAt(0)}
              </div>
              <div>
                <p className="font-medium text-sm text-gray-900 dark:text-white">
                  {v.full_name}
                </p>
                <p className="text-xs text-gray-400">{v.email}</p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <span
                className={`text-xs px-2 py-1 rounded-full font-medium ${v.is_active ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-500"}`}
              >
                {v.is_active ? "Active" : "Inactive"}
              </span>
              <button
                onClick={() => toggleVendorStatus(v.id, v.is_active)}
                className={`p-1.5 rounded-lg ${v.is_active ? "text-gray-400 hover:text-red-500" : "text-gray-400 hover:text-green-500"}`}
              >
                {v.is_active ? (
                  <UserX className="w-4 h-4" />
                ) : (
                  <UserCheck className="w-4 h-4" />
                )}
              </button>
            </div>
          </div>
        ))
      )}
    </div>
  );
}
