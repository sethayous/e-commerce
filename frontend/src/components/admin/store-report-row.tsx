import { ChevronDown, ChevronUp } from "lucide-react";
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { StoreDetail, StoreReport } from "@/src/types/admin";
import { formatCurrency, getInitial } from "@/src/lib/utils/format";

interface StoreReportRowProps {
  store: StoreReport;
  isExpanded: boolean;
  detail?: StoreDetail;
  onToggle: () => void;
}

/** One expandable row in the Store Reports tab; shows daily revenue + top products when open. */
export function StoreReportRow({
  store,
  isExpanded,
  detail,
  onToggle,
}: StoreReportRowProps) {
  return (
    <div className="border-b border-gray-50 dark:border-gray-800 last:border-0">
      <button
        onClick={onToggle}
        className="w-full flex items-center justify-between px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30 text-left"
      >
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-full bg-purple-100 flex items-center justify-center text-purple-600 font-bold text-xs">
            {getInitial(store.vendor_name)}
          </div>
          <div>
            <p className="font-medium text-sm text-gray-900 dark:text-white">
              {store.vendor_name}
            </p>
            <p className="text-xs text-gray-400">
              {store.product_count} products · {store.order_count} orders
            </p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <span className="font-bold text-gray-900 dark:text-white">
            {formatCurrency(store.revenue)}
          </span>
          {isExpanded ? (
            <ChevronUp className="w-4 h-4 text-gray-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-gray-400" />
          )}
        </div>
      </button>

      {isExpanded && detail && (
        <div className="px-5 pb-5 bg-gray-50 dark:bg-gray-800/30 border-t border-gray-100 dark:border-gray-800">
          <div className="pt-4 grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div>
              <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                Daily Revenue
              </h3>
              {detail.daily_revenue?.length > 0 ? (
                <ResponsiveContainer width="100%" height={140}>
                  <BarChart data={detail.daily_revenue}>
                    <XAxis
                      dataKey="date"
                      tick={{ fontSize: 10 }}
                      tickFormatter={(value) => String(value ?? "").slice(5)}
                    />
                    <YAxis
                      tick={{ fontSize: 10 }}
                      tickFormatter={(value) => `$${Number(value ?? 0)}`}
                    />
                    <Tooltip
                      formatter={(value) => [
                        formatCurrency(Number(value ?? 0)),
                      ]}
                    />
                    <Bar
                      dataKey="revenue"
                      fill="#ed7620"
                      radius={[2, 2, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p className="text-sm text-gray-400 py-4 text-center">
                  No sales this period
                </p>
              )}
            </div>
            <div>
              <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                Top Products
              </h3>
              <div className="space-y-2">
                {(detail.top_products ?? []).slice(0, 5).map((p, i) => (
                  <div key={i} className="flex justify-between text-sm">
                    <span className="truncate text-gray-700 dark:text-gray-300">
                      {i + 1}. {p.name}
                    </span>
                    <span className="font-semibold ml-2 text-gray-900 dark:text-white">
                      {formatCurrency(p.revenue)}
                    </span>
                  </div>
                ))}
                {!detail.top_products?.length && (
                  <p className="text-sm text-gray-400">No sales yet</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
