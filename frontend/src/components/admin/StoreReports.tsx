{
  /* Store Reports */
}
{
  tab === "store-reports" && (
    <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
      <div className="p-5 border-b border-gray-100 dark:border-gray-800">
        <h2 className="font-semibold text-gray-900 dark:text-white">
          All Stores · Last 30 Days
        </h2>
      </div>
      {stores.length === 0 ? (
        <div className="py-12 text-center text-gray-400">No stores yet</div>
      ) : (
        stores.map((store: any) => (
          <div
            key={store.vendor_id}
            className="border-b border-gray-50 dark:border-gray-800 last:border-0"
          >
            <button
              onClick={() => {
                if (selectedStore === store.vendor_id) {
                  setSelectedStore(null);
                  setStoreDetail(null);
                } else {
                  setSelectedStore(store.vendor_id);
                  loadStoreDetail(store.vendor_id);
                }
              }}
              className="w-full flex items-center justify-between px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30 text-left"
            >
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-full bg-purple-100 flex items-center justify-center text-purple-600 font-bold text-xs">
                  {store.vendor_name.charAt(0)}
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
                  ${store.revenue.toFixed(2)}
                </span>
                {selectedStore === store.vendor_id ? (
                  <ChevronUp className="w-4 h-4 text-gray-400" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-gray-400" />
                )}
              </div>
            </button>
            {selectedStore === store.vendor_id && storeDetail && (
              <div className="px-5 pb-5 bg-gray-50 dark:bg-gray-800/30 border-t border-gray-100 dark:border-gray-800">
                <div className="pt-4 grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div>
                    <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-3">
                      Daily Revenue
                    </h3>
                    {storeDetail.daily_revenue?.length > 0 ? (
                      <ResponsiveContainer width="100%" height={140}>
                        <BarChart data={storeDetail.daily_revenue}>
                          <XAxis
                            dataKey="date"
                            tickFormatter={(d) => d.slice(5)}
                            tick={{ fontSize: 10 }}
                          />
                          <YAxis
                            tick={{ fontSize: 10 }}
                            tickFormatter={(v) => `$${v}`}
                          />
                          <Tooltip
                            formatter={(v: any) => [`$${Number(v).toFixed(2)}`]}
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
                      {(storeDetail.top_products ?? [])
                        .slice(0, 5)
                        .map((p: any, i: number) => (
                          <div key={i} className="flex justify-between text-sm">
                            <span className="truncate text-gray-700 dark:text-gray-300">
                              {i + 1}. {p.name}
                            </span>
                            <span className="font-semibold ml-2 text-gray-900 dark:text-white">
                              ${p.revenue.toFixed(2)}
                            </span>
                          </div>
                        ))}
                      {!storeDetail.top_products?.length && (
                        <p className="text-sm text-gray-400">No sales yet</p>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>
        ))
      )}
    </div>
  );
}
