import { Users, Package, Store, TrendingUp, ShoppingCart } from "lucide-react";

import type { PlatformDashboard } from "@/src/types/admin";

type Props = {
  platform: PlatformDashboard | null;
};

export default function KPICards({ platform }: Props) {
  if (!platform) return null;

  const cards = [
    {
      label: "Vendors",
      value: platform.vendors,
      icon: Store,
    },
    {
      label: "Customers",
      value: platform.customers,
      icon: Users,
    },
    {
      label: "Products",
      value: platform.products,
      icon: Package,
    },
    {
      label: "Revenue (30d)",
      value: `$${platform.revenue_30d.toFixed(2)}`,
      icon: TrendingUp,
    },
    {
      label: "Orders (30d)",
      value: platform.orders_30d,
      icon: ShoppingCart,
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
      {cards.map(({ label, value, icon: Icon }) => (
        <div
          key={label}
          className="rounded-xl border border-gray-100 bg-white p-4 dark:border-gray-800 dark:bg-gray-900"
        >
          <div className="mb-2 flex items-center justify-between">
            <p className="text-xs text-gray-500">{label}</p>

            <Icon size={18} className="text-gray-400" />
          </div>

          <p className="text-2xl font-bold text-gray-900 dark:text-white">
            {value}
          </p>
        </div>
      ))}
    </div>
  );
}
