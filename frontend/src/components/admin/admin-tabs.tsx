import type { AdminTab } from "@/src/types/admin";

interface AdminTabsProps {
  activeTab: AdminTab;
  vendorCount: number;
  customerCount: number;
  couponCount: number;
  onChange: (tab: AdminTab) => void;
}

const TAB_CONFIG: { key: AdminTab; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "vendors", label: "Vendors" },
  { key: "customers", label: "Customers" },
  { key: "coupons", label: "Deals & Coupons" },
  { key: "create-vendor", label: "+ Create Vendor" },
  { key: "store-reports", label: "Store Reports" },
];

/** Pill-style tab switcher. The vendor count badge is computed here from `vendorCount`. */
export function AdminTabs({
  activeTab,
  vendorCount,
  customerCount,
  couponCount,
  onChange,
}: AdminTabsProps) {
  return (
    <div className="flex gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl w-fit flex-wrap">
      {TAB_CONFIG.map((t) => (
        <button
          key={t.key}
          onClick={() => onChange(t.key)}
          className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${
            activeTab === t.key
              ? "bg-white dark:bg-gray-700 text-gray-900 dark:text-white shadow-sm"
              : "text-gray-500 hover:text-gray-700"
          }`}
        >
          {t.key === "vendors"
            ? `${t.label} (${vendorCount})`
            : t.key === "customers"
              ? `${t.label} (${customerCount})`
              : t.key === "coupons"
                ? `${t.label} (${couponCount})`
                : t.label}
        </button>
      ))}
    </div>
  );
}
