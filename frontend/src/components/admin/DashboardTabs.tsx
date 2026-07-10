import { ADMIN_TABS } from "@/src/types/admin";

const tabs = ADMIN_TABS.map((tab) => ({
  ...tab,
  label: tab.key === "vendors" ? `Vendors (${vendorCount})` : tab.label,
}));

{
  /* Tabs */
}
<div className="flex gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl w-fit flex-wrap">
  {TABS.map((t) => (
    <button
      key={t.key}
      onClick={() => changeTab(t.key)}
      className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${tab === t.key ? "bg-white dark:bg-gray-700 text-gray-900 dark:text-white shadow-sm" : "text-gray-500 hover:text-gray-700"}`}
    >
      {t.label}
    </button>
  ))}
</div>;

{
  /* Overview */
}
{
  tab === "overview" && stores.length > 0 && (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
      <h2 className="font-semibold text-gray-900 dark:text-white mb-5">
        Top Stores by Revenue (30d)
      </h2>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={stores.slice(0, 10)}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis dataKey="vendor_name" tick={{ fontSize: 11 }} />
          <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
          <Tooltip
            formatter={(v: any) => [`$${Number(v).toFixed(2)}`, "Revenue"]}
          />
          <Bar dataKey="revenue" fill="#ed7620" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
{
  tab === "overview" && stores.length === 0 && (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-12 text-center">
      <Store className="w-12 h-12 mx-auto mb-3 text-gray-200 dark:text-gray-700" />
      <p className="text-gray-500">
        No vendor stores yet. Create a vendor to get started.
      </p>
      <button
        onClick={() => changeTab("create-vendor")}
        className="mt-4 text-sm text-orange-500 font-medium hover:text-orange-600"
      >
        Create first vendor →
      </button>
    </div>
  );
}
