import type { VendorDashboard } from "@/src/types/vendor";
import { formatCurrency } from "@/src/lib/utils/format";

interface KpiGridProps {
  dashboard: VendorDashboard;
}

/** The four KPI cards: today's revenue, monthly revenue, total orders, active products. */
export function KpiGrid({ dashboard }: KpiGridProps) {
  const kpis = [
    {
      label: "Today's Revenue",
      value: formatCurrency(dashboard.revenue?.today ?? 0),
    },
    {
      label: "Monthly Revenue",
      value: formatCurrency(dashboard.revenue?.this_month ?? 0),
    },
    { label: "Total Orders", value: dashboard.orders?.total ?? 0 },
    { label: "Active Products", value: dashboard.products?.total ?? 0 },
  ];

  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      {kpis.map(({ label, value }) => (
        <div
          key={label}
          className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5"
        >
          <p className="text-sm text-gray-500">{label}</p>
          <p className="text-2xl font-bold text-gray-900 dark:text-white mt-1">
            {value}
          </p>
        </div>
      ))}
    </div>
  );
}
