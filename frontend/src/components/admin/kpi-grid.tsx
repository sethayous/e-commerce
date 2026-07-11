import type { PlatformStats } from "@/src/types/admin";
import { formatCurrency } from "@/src/lib/utils/format";

interface KpiGridProps {
  platform: PlatformStats;
}

/** The row of five KPI cards at the top of the dashboard. */
export function KpiGrid({ platform }: KpiGridProps) {
  const kpis = [
    { label: "Vendors", value: platform.vendors },
    { label: "Customers", value: platform.customers },
    { label: "Products", value: platform.products },
    { label: "Revenue (30d)", value: formatCurrency(platform.revenue_30d) },
    { label: "Orders (30d)", value: platform.orders_30d },
  ];

  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
      {kpis.map(({ label, value }) => (
        <div
          key={label}
          className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-4"
        >
          <p className="text-xs text-gray-500 mb-1">{label}</p>
          <p className="text-xl font-bold text-gray-900 dark:text-white">
            {value}
          </p>
        </div>
      ))}
    </div>
  );
}
