import type { VendorTab } from "@/src/types/vendor";

interface VendorTabsProps {
  activeTab: VendorTab;
  onChange: (tab: VendorTab) => void;
}

const TABS: VendorTab[] = ["overview", "orders", "products", "store"];

/** Pill-style tab switcher for the vendor dashboard. */
export function VendorTabs({ activeTab, onChange }: VendorTabsProps) {
  return (
    <div className="flex gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl w-fit">
      {TABS.map((t) => (
        <button
          key={t}
          onClick={() => onChange(t)}
          className={`px-5 py-2 rounded-lg text-sm font-medium capitalize transition-all ${
            activeTab === t
              ? "bg-white dark:bg-gray-700 text-gray-900 dark:text-white shadow-sm"
              : "text-gray-500 hover:text-gray-700"
          }`}
        >
          {t}
        </button>
      ))}
    </div>
  );
}
