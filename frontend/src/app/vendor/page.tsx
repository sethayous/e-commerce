"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { useAuthStore } from "@/src/store/auth-store";
import {
  TrendingUp,
  Package,
  ShoppingBag,
  Download,
  Plus,
  Edit2,
  Trash2,
  Search,
  AlertTriangle,
  BarChart2,
} from "lucide-react";

type Tab = "overview" | "orders" | "products";

const STATUS_COLOR: Record<string, string> = {
  pending: "bg-yellow-100 text-yellow-700",
  confirmed: "bg-blue-100   text-blue-700",
  processing: "bg-purple-100 text-purple-700",
  shipped: "bg-orange-100 text-orange-700",
  delivered: "bg-green-100  text-green-700",
  cancelled: "bg-red-100    text-red-700",
};

export default function VendorDashboardPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const user = useAuthStore((s) => s.user);
  const isAuthenticated = useAuthStore((s) => s.user !== null);
  const hasHydrated = useAuthStore((s) => s._hasHydrated);

  const urlTab = (searchParams.get("tab") as Tab) || "overview";
  const [tab, setTab] = useState<Tab>(urlTab);

  const [dashboard, setDashboard] = useState<any>(null);
  const [dailyData, setDailyData] = useState<any[]>([]);
  const [monthlyData, setMonthlyData] = useState<any[]>([]);
  const [orders, setOrders] = useState<any[]>([]);
  const [orderSummary, setOrderSummary] = useState<any>(null);
  const [products, setProducts] = useState<any[]>([]);
  const [productSearch, setProductSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [exportLoading, setExportLoading] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);

  const BASE =
    process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
  const hdr = useCallback(
    () => ({
      Authorization: `Bearer ${localStorage.getItem("access_token") ?? ""}`,
      "Content-Type": "application/json",
    }),
    [],
  );

  useEffect(() => {
    if (!hasHydrated) return; // wait for localStorage to load
    if (!isAuthenticated) {
      router.push("/auth/login");
      return;
    }
    if (user && !["vendor", "admin", "super_admin"].includes(user.role)) {
      router.push("/");
      return;
    }
    loadDashboard();
  }, [hasHydrated, isAuthenticated, user]);

  // Sync tab from URL
  useEffect(() => {
    setTab(urlTab);
  }, [urlTab]);

  function changeTab(t: Tab) {
    setTab(t);
    router.push(`/vendor?tab=${t}`, { scroll: false });
  }

  async function loadDashboard() {
    setLoading(true);
    try {
      const [dash, daily, monthly, ord, summary] = await Promise.all([
        fetch(`${BASE}/vendor/dashboard`, { headers: hdr() }).then((r) =>
          r.json(),
        ),
        fetch(`${BASE}/vendor/revenue/daily?days=30`, { headers: hdr() }).then(
          (r) => r.json(),
        ),
        fetch(`${BASE}/vendor/revenue/monthly`, { headers: hdr() }).then((r) =>
          r.json(),
        ),
        fetch(`${BASE}/vendor/orders?page_size=20`, { headers: hdr() }).then(
          (r) => r.json(),
        ),
        fetch(`${BASE}/vendor/orders/summary`, { headers: hdr() }).then((r) =>
          r.json(),
        ),
      ]);
      setDashboard(dash);
      setDailyData(Array.isArray(daily) ? daily : []);
      setMonthlyData(Array.isArray(monthly) ? monthly : []);
      setOrders(ord.items ?? []);
      setOrderSummary(summary);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }

  async function loadProducts() {
    const q = productSearch
      ? `&search=${encodeURIComponent(productSearch)}`
      : "";
    const r = await fetch(`${BASE}/vendor/products?page_size=100${q}`, {
      headers: hdr(),
    });
    const data = await r.json();
    // Only show active products (inactive = deleted)
    setProducts((data.items ?? []).filter((p: any) => p.is_active));
  }

  useEffect(() => {
    if (tab === "products") loadProducts();
  }, [tab, productSearch]);

  async function handleDeleteProduct(productId: string) {
    await fetch(`${BASE}/products/${productId}`, {
      method: "DELETE",
      headers: hdr(),
    });
    setDeleteConfirm(null);
    // Remove immediately from UI
    setProducts((prev) => prev.filter((p) => p.id !== productId));
  }

  async function handleExport() {
    setExportLoading(true);
    try {
      const res = await fetch(`${BASE}/vendor/reports/export?days=30`, {
        headers: hdr(),
      });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `vendor_report_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setExportLoading(false);
    }
  }

  if (loading)
    return (
      <div className="max-w-7xl mx-auto px-4 py-8 animate-pulse space-y-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div
            key={i}
            className="h-20 bg-gray-100 dark:bg-gray-800 rounded-xl"
          />
        ))}
      </div>
    );

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            Vendor Portal
          </h1>
          <p className="text-sm text-gray-500 mt-0.5">
            {user?.full_name} · {user?.email}
          </p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={handleExport}
            disabled={exportLoading}
            className="flex items-center gap-2 text-sm px-4 py-2 rounded-lg border border-gray-200 dark:border-gray-700 hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            {exportLoading ? "Exporting…" : "Export CSV"}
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

      {/* KPI Cards */}
      {dashboard && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            {
              label: "Today's Revenue",
              value: `$${(dashboard?.revenue?.today ?? 0).toFixed(2)}`,
              color: "text-green-600  bg-green-50",
            },
            {
              label: "Monthly Revenue",
              value: `$${(dashboard?.revenue?.this_month ?? 0).toFixed(2)}`,
              color: "text-blue-600   bg-blue-50",
            },
            {
              label: "Total Orders",
              value: dashboard?.orders?.total ?? 0,
              color: "text-purple-600 bg-purple-50",
            },
            {
              label: "Active Products",
              value: dashboard?.products?.total ?? 0,
              color: "text-orange-600 bg-orange-50",
            },
          ].map(({ label, value, color }) => (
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
      )}

      {/* Order status pills */}
      {orderSummary && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-5">
          <p className="text-sm font-semibold text-gray-700 dark:text-gray-300 mb-3">
            Order Status Breakdown
          </p>
          <div className="flex flex-wrap gap-2">
            {Object.entries(orderSummary).map(([status, count]) => (
              <span
                key={status}
                className={`px-3 py-1 rounded-full text-xs font-medium capitalize ${STATUS_COLOR[status] ?? "bg-gray-100 text-gray-600"}`}
              >
                {status}: {count as number}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 bg-gray-100 dark:bg-gray-800 p-1 rounded-xl w-fit">
        {(["overview", "orders", "products"] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => changeTab(t)}
            className={`px-5 py-2 rounded-lg text-sm font-medium capitalize transition-all ${tab === t ? "bg-white dark:bg-gray-700 text-gray-900 dark:text-white shadow-sm" : "text-gray-500 hover:text-gray-700"}`}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Overview */}
      {tab === "overview" && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
            <h2 className="font-semibold text-gray-900 dark:text-white mb-4">
              Daily Revenue (30 Days)
            </h2>
            {dailyData.length > 0 ? (
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={dailyData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(d) => d.slice(5)}
                    tick={{ fontSize: 11 }}
                  />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    tickFormatter={(v) => `$${v}`}
                  />
                  <Tooltip
                    formatter={(v: any) => [
                      `$${Number(v).toFixed(2)}`,
                      "Revenue",
                    ]}
                  />
                  <Line
                    type="monotone"
                    dataKey="revenue"
                    stroke="#ed7620"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <p className="text-gray-400 text-sm text-center py-16">
                No sales data yet
              </p>
            )}
          </div>
          <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
            <h2 className="font-semibold text-gray-900 dark:text-white mb-4">
              Monthly Revenue (12 Months)
            </h2>
            {monthlyData.length > 0 ? (
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={monthlyData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    tickFormatter={(v) => `$${v}`}
                  />
                  <Tooltip
                    formatter={(v: any) => [
                      `$${Number(v).toFixed(2)}`,
                      "Revenue",
                    ]}
                  />
                  <Bar dataKey="revenue" fill="#ed7620" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <p className="text-gray-400 text-sm text-center py-16">
                No sales data yet
              </p>
            )}
          </div>
        </div>
      )}

      {/* Orders */}
      {tab === "orders" && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
          <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex items-center justify-between">
            <h2 className="font-semibold text-gray-900 dark:text-white">
              Recent Orders
            </h2>
            <span className="text-sm text-gray-400">Latest 20</span>
          </div>
          {orders.length === 0 ? (
            <div className="py-16 text-center text-gray-400">
              <ShoppingBag className="w-10 h-10 mx-auto mb-2 opacity-30" />
              <p>No orders yet</p>
            </div>
          ) : (
            <div className="divide-y divide-gray-50 dark:divide-gray-800">
              {orders.map((o: any) => (
                <div
                  key={o.id}
                  className="flex items-center justify-between px-5 py-4 hover:bg-gray-50 dark:hover:bg-gray-800/30"
                >
                  <div>
                    <p className="font-mono text-sm font-bold text-gray-900 dark:text-white">
                      {o.order_number}
                    </p>
                    <p className="text-xs text-gray-400 mt-0.5">
                      {new Date(o.created_at).toLocaleDateString("en-US", {
                        month: "short",
                        day: "numeric",
                        year: "numeric",
                      })}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span
                      className={`text-xs font-semibold px-2.5 py-1 rounded-full capitalize ${STATUS_COLOR[o.status] ?? ""}`}
                    >
                      {o.status}
                    </span>
                    <span className="font-bold text-sm text-gray-900 dark:text-white">
                      ${parseFloat(o.total_amount).toFixed(2)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Products */}
      {tab === "products" && (
        <div className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 overflow-hidden">
          <div className="p-5 border-b border-gray-100 dark:border-gray-800 flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
            <h2 className="font-semibold text-gray-900 dark:text-white">
              My Products ({products.length})
            </h2>
            <div className="flex gap-2 w-full sm:w-auto">
              <div className="relative flex-1 sm:w-64">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  type="search"
                  placeholder="Search…"
                  value={productSearch}
                  onChange={(e) => setProductSearch(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 focus:outline-none focus:ring-2 focus:ring-orange-500"
                />
              </div>
              <Link
                href="/vendor/products/new"
                className="flex items-center gap-1.5 text-sm font-medium px-3 py-2 bg-orange-500 hover:bg-orange-600 text-white rounded-lg"
              >
                <Plus className="w-4 h-4" />
                Add
              </Link>
            </div>
          </div>
          {products.length === 0 ? (
            <div className="py-16 text-center text-gray-400">
              <Package className="w-10 h-10 mx-auto mb-2 opacity-30" />
              <p className="mb-3">No products yet</p>
              <Link
                href="/vendor/products/new"
                className="text-sm text-orange-500 font-medium hover:text-orange-600"
              >
                + Add your first product
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-gray-100 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
                    {[
                      "Product",
                      "SKU",
                      "Price",
                      "Stock",
                      "Rating",
                      "Actions",
                    ].map((h) => (
                      <th
                        key={h}
                        className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50 dark:divide-gray-800">
                  {products.map((p: any) => (
                    <tr
                      key={p.id}
                      className="hover:bg-gray-50 dark:hover:bg-gray-800/30"
                    >
                      <td className="px-4 py-3 max-w-45">
                        <p className="font-medium text-gray-900 dark:text-white truncate">
                          {p.name}
                        </p>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-gray-500">
                        {p.sku}
                      </td>
                      <td className="px-4 py-3 font-semibold">
                        ${p.base_price.toFixed(2)}
                        {p.sale_price && (
                          <span className="ml-1 text-xs text-red-500">
                            ${p.sale_price.toFixed(2)}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`font-semibold ${p.stock <= 5 ? "text-red-500" : p.stock <= 20 ? "text-yellow-500" : "text-green-600"}`}
                        >
                          {p.stock}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-gray-500">
                        {parseFloat(p.average_rating).toFixed(1)} ⭐
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-1">
                          <Link
                            href={`/vendor/products/${p.id}/edit`}
                            className="p-1.5 text-gray-400 hover:text-orange-500 transition-colors"
                            title="Edit"
                          >
                            <Edit2 className="w-4 h-4" />
                          </Link>
                          <button
                            onClick={() => setDeleteConfirm(p.id)}
                            className="p-1.5 text-gray-400 hover:text-red-500 transition-colors"
                            title="Delete"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Delete modal */}
      {deleteConfirm && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-gray-900 rounded-2xl p-6 max-w-sm w-full shadow-2xl">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-full bg-red-100 flex items-center justify-center">
                <AlertTriangle className="w-5 h-5 text-red-500" />
              </div>
              <h3 className="font-bold text-gray-900 dark:text-white">
                Delete Product
              </h3>
            </div>
            <p className="text-sm text-gray-500 mb-6">
              This will permanently deactivate the product and remove it from
              all listings.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => setDeleteConfirm(null)}
                className="flex-1 py-2.5 rounded-xl border border-gray-200 dark:border-gray-700 text-sm font-medium text-gray-700 dark:text-gray-300"
              >
                Cancel
              </button>
              <button
                onClick={() => handleDeleteProduct(deleteConfirm)}
                className="flex-1 py-2.5 rounded-xl bg-red-500 hover:bg-red-600 text-white text-sm font-semibold"
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
